from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from incident_desk.domain import parse_utc
from .parse_original import ParsedSource, parse_source_file, read_bytes, sha256_bytes


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str]
    warnings: list[str]
    parsed: ParsedSource | None = None
    file_sha256: str | None = None
    byte_size: int | None = None


def _is_utc(value: str | None) -> bool:
    if value is None:
        return True
    try:
        parse_utc(value)
        return True
    except Exception:
        return False


def validate_manifest_entry(entry: dict[str, Any], repo_root: Path) -> list[str]:
    errors: list[str] = []
    required = ["path", "sha256", "bytes", "source_id", "version_id", "format", "source_owner", "authority_class", "access_rule"]
    for k in required:
        if k not in entry:
            errors.append(f"manifest missing {k}")
    corpus_root = (repo_root / "data/corpus").resolve()
    p = (repo_root / entry.get("path", "")).resolve()
    if not p.is_relative_to(corpus_root) or p == corpus_root:
        errors.append("manifest path must remain within data/corpus")
        return errors
    if not p.exists():
        errors.append(f"manifest path missing: {entry.get('path')}")
        return errors
    data = read_bytes(p)
    actual = sha256_bytes(data)
    if actual != entry.get("sha256"):
        errors.append(f"sha256 mismatch for {entry.get('path')}: manifest={entry.get('sha256')} actual={actual}")
    if len(data) != entry.get("bytes"):
        errors.append(f"byte size mismatch for {entry.get('path')}: manifest={entry.get('bytes')} actual={len(data)}")
    for tfield in ["recorded_at_utc", "effective_from_utc", "effective_to_utc", "observed_at_utc", "published_at_utc", "scenario_published_at_utc"]:
        if tfield in entry and entry[tfield] is not None and not _is_utc(str(entry[tfield])):
            errors.append(f"invalid UTC timestamp {tfield} in {entry.get('path')}")
    return errors


def cross_check(entry: dict[str, Any], parsed: ParsedSource) -> list[str]:
    errors: list[str] = []
    expected_spans = entry.get("span_ids") or []
    parsed_ids = [s.span_id for s in parsed.spans]
    # multi-record files use compact citation-form ids in the manifest: SOURCE:VER#SPAN
    remaining = list(parsed_ids)
    for expected in expected_spans:
        span_id = expected.replace(":", "@", 1) if ":" in expected and "#" in expected else expected
        if span_id in remaining:
            remaining.remove(span_id)
        else:
            errors.append(f"manifest span missing from parsed output: {expected} (span_id={span_id})")
    if remaining:
        errors.append(f"parsed spans absent from manifest: {remaining}")
    if not expected_spans and len(parsed_ids) != 1:
        errors.append(f"manifest has no span_ids for source with {len(parsed_ids)} parsed spans")
    compact_ids = [x for x in expected_spans if ":" in x and "#" in x]
    # check IDs in typed rows when present; multi-record files carry per-row identities
    for rows in parsed.typed_rows.values():
        for row in rows:
            if not compact_ids:
                if "source_id" in row and row["source_id"] != entry["source_id"]:
                    errors.append(f"source_id mismatch: parsed={row['source_id']} manifest={entry['source_id']}")
                if "version_id" in row and row["version_id"] != entry["version_id"]:
                    errors.append(f"version_id mismatch: parsed={row['version_id']} manifest={entry['version_id']}")
            for tfield in ["recorded_at_utc", "effective_from_utc", "effective_to_utc", "observed_at_utc", "effective_at_utc"]:
                if tfield in row and row[tfield] is not None and not _is_utc(str(row[tfield])):
                    errors.append(f"invalid UTC in parsed row {tfield}={row[tfield]}")
            if row.get("effective_from_utc") and row.get("effective_to_utc"):
                if parse_utc(row["effective_to_utc"]) <= parse_utc(row["effective_from_utc"]):
                    errors.append("effective interval must be half-open with end > start")
            # synthetic signature flags are metadata only
            if "signature_valid" in row and row["signature_valid"] not in {True, False}:
                errors.append("signature_valid must be boolean metadata")
    for kind in ("ownership", "grant", "revocation"):
        for row in parsed.typed_rows.get(kind, []):
            if row.get("signed") is not True:
                errors.append(f"{kind} requires explicit signed=true metadata")
            if row.get("signature_valid") is not True:
                errors.append(f"{kind} requires explicit valid synthetic signature metadata")
            if kind == "ownership" and row.get("approval_status") != "approved":
                errors.append("ownership requires explicit business approval")
            if kind == "grant" and row.get("approved") is not True:
                errors.append("grant requires explicit business approval")
            if kind == "revocation" and row.get("revoked") is not True:
                errors.append("revocation requires explicit revoked=true")
    return errors


def validate_source_file(entry: dict[str, Any], repo_root: Path) -> ValidationResult:
    errors = validate_manifest_entry(entry, repo_root)
    if errors:
        return ValidationResult(False, errors, [], None)
    path = (repo_root / entry["path"]).resolve()
    data = read_bytes(path)
    try:
        parsed = parse_source_file(path, entry)
    except Exception as e:
        return ValidationResult(False, [f"parse failed: {type(e).__name__}: {e}"], [], None, sha256_bytes(data), len(data))
    errors.extend(cross_check(entry, parsed))
    warnings: list[str] = []
    # authority-specific warnings
    if entry.get("authority_class") in {"malicious_untrusted", "invalid_malformed"}:
        warnings.append("source is untrusted/malformed by manifest classification; must not be published")
    return ValidationResult(ok=len(errors) == 0, errors=errors, warnings=warnings, parsed=parsed, file_sha256=sha256_bytes(data), byte_size=len(data))
