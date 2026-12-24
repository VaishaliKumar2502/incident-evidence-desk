from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from psycopg import Connection

from incident_desk.db import repository as repo
from incident_desk.db.postgres import transaction
from .parse_original import PARSER_VERSION
from .validate import validate_source_file


class ImportErrorWithReport(Exception):
    def __init__(self, code: str, message: str, report: dict[str, Any]):
        super().__init__(message)
        self.code = code
        self.message = message
        self.report = report


NON_PUBLISHABLE_CLASSES = {
    "invalid_malformed", "malicious_untrusted", "rejected_overlap_import",
    "duplicate_import", "withdrawn_record", "test_metadata",
}


def load_manifest(repo_root: Path) -> dict[str, Any]:
    return json.loads((repo_root / "data/corpus/manifest.json").read_text())


def manifest_entry_for_path(manifest: dict[str, Any], source_path: str) -> dict[str, Any]:
    for entry in manifest.get("entries", []):
        if entry["path"] == source_path:
            return entry
    raise KeyError(f"no manifest entry for {source_path}")


def _quarantine_report(entry: dict[str, Any], errors: list[str], *, sha256: str | None = None, byte_size: int | None = None) -> dict[str, Any]:
    return {
        "source_path": entry.get("path"),
        "source_id": entry.get("source_id"),
        "version_id": entry.get("version_id"),
        "sha256": sha256 or entry.get("sha256"),
        "byte_size": byte_size or entry.get("bytes"),
        "errors": errors,
        "parser_version": PARSER_VERSION,
    }


def validate_only(repo_root: Path, source_path: str) -> dict[str, Any]:
    manifest = load_manifest(repo_root)
    entry = manifest_entry_for_path(manifest, source_path)
    result = validate_source_file(entry, repo_root)
    return {
        "ok": result.ok,
        "source_path": source_path,
        "source_id": entry["source_id"],
        "version_id": entry["version_id"],
        "sha256": result.file_sha256,
        "errors": result.errors,
        "warnings": result.warnings,
        "parsed_span_ids": [s.span_id for s in (result.parsed.spans if result.parsed else [])],
    }


def _record_quarantine(url: str | None, entry: dict[str, Any], report: dict[str, Any], code: str) -> None:
    with transaction(url) as conn:
        attempt_id = repo.insert_import_attempt(
            conn,
            {
                "command": "import",
                "source_path": entry.get("path"),
                "source_id": entry.get("source_id"),
                "version_id": entry.get("version_id"),
                "content_sha256": report.get("sha256"),
                "parser_version": PARSER_VERSION,
                "status": "started",
            },
        )
        repo.finish_import_attempt(conn, attempt_id, status="quarantined", error_code=code, error_detail="; ".join(report.get("errors", []))[:1000], quarantine_report=report)


def import_source(conn: Connection, repo_root: Path, source_path: str, *, publish: bool = False, scenario_id: str | None = None, db_url: str | None = None) -> dict[str, Any]:
    manifest = load_manifest(repo_root)
    entry = manifest_entry_for_path(manifest, source_path)
    result = validate_source_file(entry, repo_root)
    if not result.ok:
        report = _quarantine_report(entry, result.errors, sha256=result.file_sha256, byte_size=result.byte_size)
        _record_quarantine(db_url, entry, report, "VALIDATION_FAILED")
        raise ImportErrorWithReport("VALIDATION_FAILED", "source failed validation/quarantine", report)

    existing = repo.get_source_version(conn, entry["source_id"], entry["version_id"])
    if existing:
        if existing["content_sha256"] != result.file_sha256:
            report = _quarantine_report(entry, ["same source_id/version_id but content hash differs"], sha256=result.file_sha256, byte_size=result.byte_size)
            _record_quarantine(db_url, entry, report, "IMMUTABLE_ID_CONFLICT")
            raise ImportErrorWithReport("IMMUTABLE_ID_CONFLICT", "changed bytes under same source/version id", report)
        attempt_id = repo.insert_import_attempt(conn, {"command": "import", "source_path": source_path, "source_id": entry.get("source_id"), "version_id": entry.get("version_id"), "content_sha256": entry.get("sha256"), "parser_version": PARSER_VERSION, "status": "started"})
        repo.finish_import_attempt(conn, attempt_id, status="idempotent")
        return {"status": "idempotent", "source_version_id": existing["id"], "source_id": entry["source_id"], "version_id": entry["version_id"]}

    if entry.get("authority_class") in NON_PUBLISHABLE_CLASSES:
        report = _quarantine_report(entry, [f"authority_class {entry.get('authority_class')} is not publishable as accepted truth"], sha256=result.file_sha256, byte_size=result.byte_size)
        _record_quarantine(db_url, entry, report, "NOT_PUBLISHABLE")
        raise ImportErrorWithReport("NOT_PUBLISHABLE", "source is quarantined by policy", report)

    parsed = result.parsed
    assert parsed is not None
    attempt_id = repo.insert_import_attempt(conn, {"command": "import", "source_path": source_path, "source_id": entry.get("source_id"), "version_id": entry.get("version_id"), "content_sha256": entry.get("sha256"), "parser_version": PARSER_VERSION, "status": "started"})

    sv_id = repo.insert_source_version(
        conn,
        {
            "source_id": entry["source_id"],
            "version_id": entry["version_id"],
            "source_kind": parsed.source_kind,
            "format": entry["format"],
            "source_owner": entry["source_owner"],
            "authority_class": entry["authority_class"],
            "access_rule": entry["access_rule"],
            "original_path": entry["path"],
            "content_sha256": result.file_sha256,
            "byte_size": result.byte_size,
            "parser_version": PARSER_VERSION,
            "status": "accepted",
            "recorded_at_utc": entry.get("recorded_at_utc"),
            "effective_from_utc": entry.get("effective_from_utc"),
            "effective_to_utc": entry.get("effective_to_utc"),
            "observed_at_utc": entry.get("observed_from_utc"),
            "manifest_scenario_published_at_utc": entry.get("published_at_utc"),
            "manifest_json": entry,
        },
    )
    for span in parsed.spans:
        if "@" in span.span_id and "#" in span.span_id:
            logical_source, rest = span.span_id.split("@", 1)
            logical_version, logical_span = rest.split("#", 1)
        else:
            logical_source, logical_version, logical_span = entry["source_id"], entry["version_id"], span.span_id
        repo.insert_span(conn, sv_id, {
            "span_id": span.span_id, "locator_type": span.locator_type,
            "locator": span.locator, "text": span.text,
            "citation_source_id": logical_source,
            "citation_version_id": logical_version,
            "citation_span_id": logical_span,
        })

    for row in parsed.typed_rows.get("ownership", []):
        repo.insert_typed_record(conn, "ownership_records", {
            "source_version_id": sv_id, "span_id": row["span_id"], "service_id": row["service_id"], "owner_team": row["owner_team"],
            "recorded_at_utc": row["recorded_at_utc"], "effective_from_utc": row["effective_from_utc"], "effective_to_utc": row["effective_to_utc"],
            "signed": row["signed"], "signature_valid": row["signature_valid"], "approval_status": row["approval_status"], "supersedes_version_id": row.get("supersedes_version_id"),
        })
    for row in parsed.typed_rows.get("alert", []):
        repo.insert_typed_record(conn, "alert_records", {
            "source_version_id": sv_id, "span_id": row["span_id"], "alert_id": row["alert_id"], "service_id": row["service_id"],
            "observed_at_utc": row["observed_at_utc"], "recorded_at_utc": row["recorded_at_utc"], "severity": row.get("severity"), "signal": row.get("signal"), "summary": row["summary"],
        })
    for row in parsed.typed_rows.get("grant", []):
        repo.insert_typed_record(conn, "approval_grants", {
            "source_version_id": sv_id, "span_id": row["span_id"], "incident_id": row["incident_id"], "service_id": row["service_id"], "action": row["action"],
            "approved": row["approved"], "signed": row["signed"], "signature_valid": row["signature_valid"], "recorded_at_utc": row["recorded_at_utc"],
            "effective_from_utc": row["effective_from_utc"], "effective_to_utc": row["effective_to_utc"], "approver_role": row.get("approver_role"),
        })
    for row in parsed.typed_rows.get("revocation", []):
        repo.insert_typed_record(conn, "approval_revocations", {
            "source_version_id": sv_id, "span_id": row["span_id"], "incident_id": row["incident_id"], "service_id": row["service_id"], "action": row["action"],
            "revoked": row["revoked"], "signed": row["signed"], "signature_valid": row["signature_valid"], "recorded_at_utc": row["recorded_at_utc"],
            "effective_at_utc": row["effective_at_utc"], "revokes_source_id": row["revokes_source_id"], "revokes_version_id": row["revokes_version_id"], "approver_role": row.get("approver_role"),
        })
    for row in parsed.typed_rows.get("roster", []):
        repo.insert_typed_record(conn, "roster_records", {
            "source_version_id": sv_id, "span_id": row["span_id"], "service_id": row["service_id"], "owner_team": row["owner_team"], "primary_contact": row["primary_contact"],
            "secondary_contact": row.get("secondary_contact"), "recorded_at_utc": row["recorded_at_utc"], "effective_from_utc": row["effective_from_utc"], "effective_to_utc": row["effective_to_utc"],
        })
    for row in parsed.typed_rows.get("dependency", []):
        repo.insert_typed_record(conn, "dependency_edges", {
            "source_version_id": sv_id, "span_id": row["span_id"], "from_service": row["from_service"], "to_service": row["to_service"], "direction": row["direction"],
            "relation": row["relation"], "recorded_at_utc": row["recorded_at_utc"], "effective_from_utc": row["effective_from_utc"], "effective_to_utc": row["effective_to_utc"],
        })

    published_revision_id = None
    if publish:
        revision_id = repo.create_revision(conn, scenario_id=scenario_id, note=f"publish {source_path}", status="draft")
        cur = repo.current_published_revision(conn)
        if cur:
            for m in repo.revision_members(conn, int(cur["revision_id"])):
                # replace previous accepted version of the same physical source ID
                if m["source_id"] == entry["source_id"] and m["status"] == "accepted":
                    continue
                if m["status"] == "accepted":
                    repo.add_revision_member(conn, revision_id, int(m["id"]), scenario_published_at_utc=m.get("scenario_published_at_utc") or (m.get("manifest_json") or {}).get("published_at_utc"))
        repo.add_revision_member(conn, revision_id, sv_id, scenario_published_at_utc=entry.get("published_at_utc"))
        repo.publish_revision(conn, revision_id)
        published_revision_id = revision_id

    repo.finish_import_attempt(conn, attempt_id, status="imported")
    return {
        "status": "imported",
        "source_version_id": sv_id,
        "source_id": entry["source_id"],
        "version_id": entry["version_id"],
        "span_count": len(parsed.spans),
        "published_revision_id": published_revision_id,
    }
