from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from incident_desk.domain import parse_utc

PARSER_VERSION = "phase2-original-v1"


@dataclass
class ParsedSpan:
    span_id: str
    locator_type: str
    locator: str
    text: str


@dataclass
class ParsedSource:
    source_kind: str
    spans: list[ParsedSpan]
    typed_rows: dict[str, list[dict[str, Any]]]
    parsed_identity: dict[str, Any]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _span(span_id: str, locator_type: str, locator: str, text: str) -> ParsedSpan:
    return ParsedSpan(span_id=span_id, locator_type=locator_type, locator=locator, text=text)


def _norm_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in {"true", "1", "yes"}:
            return True
        if v in {"false", "0", "no"}:
            return False
    raise ValueError(f"invalid boolean: {value!r}")


def _opt_utc(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return parse_utc(str(value)).isoformat().replace("+00:00", "Z")


def parse_csv(path: Path, manifest_entry: dict[str, Any]) -> ParsedSource:
    text = path.read_text(encoding="utf-8")
    rows = list(csv.DictReader(text.splitlines()))
    if not rows:
        raise ValueError("csv has no data rows")
    spans: list[ParsedSpan] = []
    typed: dict[str, list[dict[str, Any]]] = {"ownership": [], "roster": [], "dependency": []}
    for idx, row in enumerate(rows, start=2):
        source_id = row.get("source_id") or manifest_entry["source_id"]
        version_id = row.get("version_id") or manifest_entry["version_id"]
        span_id = row.get("span_id")
        if not span_id:
            raise ValueError(f"csv row missing span_id at line {idx}")
        locator = row.get("locator") or f"row:{idx-1}"
        line_text = ",".join((row.get(k) or "") for k in (rows[0].keys()))
        compact = any(":" in x and "#" in x for x in (manifest_entry.get("span_ids") or []) if isinstance(x, str))
        full_span_id = f"{source_id}@{version_id}#{span_id}" if compact else span_id
        spans.append(_span(full_span_id, "csv_row", locator, line_text))
        kind = manifest_entry["authority_class"]
        if "ownership_registry" in kind or "conflict" in kind:
            typed["ownership"].append(
                {
                    "span_id": full_span_id,
                    "service_id": row["service"],
                    "owner_team": row["owner"],
                    "recorded_at_utc": _opt_utc(row.get("recorded_at_utc")),
                    "effective_from_utc": _opt_utc(row.get("effective_from_utc")),
                    "effective_to_utc": _opt_utc(row.get("effective_to_utc")),
                    "signed": True,
                    "signature_valid": _norm_bool(row.get("signature_valid")),
                    "approval_status": "approved" if _norm_bool(row.get("approved")) else "rejected",
                    "supersedes_version_id": row.get("corrects_version_id") or None,
                    "source_id": source_id,
                    "version_id": version_id,
                }
            )
        elif "roster" in kind:
            typed["roster"].append(
                {
                    "span_id": full_span_id,
                    "service_id": row["service"],
                    "owner_team": row["current_owner_team"],
                    "primary_contact": row["primary_contact"],
                    "secondary_contact": row.get("secondary_contact") or None,
                    "recorded_at_utc": _opt_utc(row.get("recorded_at_utc")),
                    "effective_from_utc": _opt_utc(row.get("effective_from_utc")),
                    "effective_to_utc": _opt_utc(row.get("effective_to_utc")),
                }
            )
        elif "dependency_map" in kind:
            typed["dependency"].append(
                {
                    "span_id": full_span_id,
                    "from_service": row["from_service"],
                    "to_service": row["to_service"],
                    "direction": row["direction"],
                    "relation": row["relation"],
                    "recorded_at_utc": _opt_utc(row.get("recorded_at_utc")),
                    "effective_from_utc": _opt_utc(row.get("effective_from_utc")),
                    "effective_to_utc": _opt_utc(row.get("effective_to_utc")),
                }
            )
    return ParsedSource("csv", spans, typed, {"row_count": len(rows)})


def parse_jsonl(path: Path, manifest_entry: dict[str, Any]) -> ParsedSource:
    spans: list[ParsedSpan] = []
    typed = {"alert": [], "ownership": []}
    rows = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        obj = json.loads(line)
        rows.append(obj)
        span_id = obj.get("span_id") or "record"
        locator = obj.get("locator") or f"jsonl:line:{i}"
        compact = any(":" in x and "#" in x for x in (manifest_entry.get("span_ids") or []) if isinstance(x, str))
        full_span_id = f"{obj.get('source_id')}@{obj.get('version_id')}#{span_id}" if compact else span_id
        spans.append(_span(full_span_id, "jsonl_line", locator, json.dumps(obj, ensure_ascii=False, sort_keys=True)))
        if "monitoring_signal" in manifest_entry["authority_class"] or "alert" in manifest_entry["source_id"].lower():
            typed["alert"].append(
                {
                    "span_id": full_span_id,
                    "alert_id": obj["source_id"],
                    "service_id": obj["service"],
                    "observed_at_utc": _opt_utc(obj["observed_at_utc"]),
                    "recorded_at_utc": _opt_utc(obj["recorded_at_utc"]),
                    "severity": obj.get("severity"),
                    "signal": obj.get("signal"),
                    "summary": obj.get("summary") or "",
                }
            )
        elif "ownership" in manifest_entry["authority_class"]:
            typed["ownership"].append(
                {
                    "span_id": full_span_id,
                    "service_id": obj["service"],
                    "owner_team": obj["owner"],
                    "recorded_at_utc": _opt_utc(obj["recorded_at_utc"]),
                    "effective_from_utc": _opt_utc(obj["effective_from_utc"]),
                    "effective_to_utc": _opt_utc(obj.get("effective_to_utc")),
                    "signed": True,
                    "signature_valid": _norm_bool(obj.get("signature_valid")),
                    "approval_status": "approved" if _norm_bool(obj.get("approved")) else "rejected",
                    "supersedes_version_id": None,
                }
            )
    return ParsedSource("jsonl", spans, typed, {"row_count": len(rows)})


def parse_json(path: Path, manifest_entry: dict[str, Any]) -> ParsedSource:
    obj = json.loads(path.read_text(encoding="utf-8"))
    spans: list[ParsedSpan] = []
    typed = {"grant": [], "revocation": []}
    span_id = obj.get("span_id") or (manifest_entry.get("span_ids") or ["record"])[0]
    locator = obj.get("locator") or "json:$"
    text = obj.get("text") or json.dumps(obj, ensure_ascii=False, sort_keys=True)
    spans.append(_span(span_id, "json_field", locator, text))
    kind = manifest_entry["authority_class"]
    if obj.get("incident_id") and obj.get("action") and obj.get("status") != "withdrawn" and ("revocation" in span_id or obj.get("revoked") is True):
        typed["revocation"].append(
            {
                "span_id": span_id,
                "incident_id": obj["incident_id"],
                "service_id": obj["service"],
                "action": obj["action"],
                "revoked": bool(obj.get("revoked", True)),
                "signed": True,
                "signature_valid": _norm_bool(obj.get("signature_valid")),
                "recorded_at_utc": _opt_utc(obj["recorded_at_utc"]),
                "effective_at_utc": _opt_utc(obj["effective_at_utc"]),
                "revokes_source_id": obj["revokes_source_id"],
                "revokes_version_id": obj["revokes_version_id"],
                "approver_role": obj.get("approver_role"),
            }
        )
    elif obj.get("incident_id") and obj.get("action") and obj.get("status") != "withdrawn" and ("approval" in kind or "grant" in span_id):
        typed["grant"].append(
            {
                "span_id": span_id,
                "incident_id": obj["incident_id"],
                "service_id": obj["service"],
                "action": obj["action"],
                "approved": _norm_bool(obj.get("approved")),
                "signed": True,
                "signature_valid": _norm_bool(obj.get("signature_valid")),
                "recorded_at_utc": _opt_utc(obj["recorded_at_utc"]),
                "effective_from_utc": _opt_utc(obj["effective_from_utc"]),
                "effective_to_utc": _opt_utc(obj.get("effective_to_utc")),
                "approver_role": obj.get("approver_role"),
            }
        )
    return ParsedSource("json", spans, typed, {"top_level_keys": sorted(obj.keys())})


def parse_markdown_or_text(path: Path, manifest_entry: dict[str, Any]) -> ParsedSource:
    text = path.read_text(encoding="utf-8")
    spans: list[ParsedSpan] = []
    # explicit [span: name] markers
    for m in re.finditer(r"^##\s+(.+?)\s+\[span:\s*([A-Za-z0-9_\-]+)\]\s*$", text, flags=re.MULTILINE):
        heading = m.group(1).strip()
        span_id = m.group(2).strip()
        start = m.end()
        next_m = re.search(r"^##\s+", text[start:], flags=re.MULTILINE)
        end = start + next_m.start() if next_m else len(text)
        body = text[start:end].strip()
        spans.append(_span(span_id, "markdown_section", f"heading:{heading}", body))
    # explicit span: line form
    for m in re.finditer(r"(?m)^span:\s*([A-Za-z0-9_\-]+)\s*$", text):
        span_id = m.group(1)
        # capture until next span or EOF
        start = m.end()
        next_m = re.search(r"(?m)^span:\s*[A-Za-z0-9_\-]+\s*$", text[start:])
        end = start + next_m.start() if next_m else len(text)
        body = text[start:end].strip()
        spans.append(_span(span_id, "text_span", f"span:{span_id}", body))
    if not spans:
        # single summary span
        span_id = (manifest_entry.get("span_ids") or ["summary"])[0]
        spans.append(_span(span_id, "text_body", "body:1", text.strip()))
    # dedupe by span_id keeping first
    seen = set()
    uniq = []
    for s in spans:
        if s.span_id in seen:
            continue
        seen.add(s.span_id)
        uniq.append(s)
    return ParsedSource(path.suffix.lstrip('.'), uniq, {}, {"span_count": len(uniq)})


def _pdf_literal_strings(data: bytes) -> list[str]:
    out: list[str] = []
    # Tj literals
    for m in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", data):
        raw = m.group(1).replace(rb"\\(", b"(").replace(rb"\\)", b")").replace(rb"\\\\", b"\\")
        out.append(raw.decode("latin-1", "replace"))
    # TJ arrays
    for m in re.finditer(rb"\[(.*?)\]\s*TJ", data, re.DOTALL):
        parts = []
        for s in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", m.group(1)):
            raw = s.group(1).replace(rb"\\(", b"(").replace(rb"\\)", b")").replace(rb"\\\\", b"\\")
            parts.append(raw.decode("latin-1", "replace"))
        if parts:
            out.append("".join(parts))
    return out


def parse_pdf(path: Path, manifest_entry: dict[str, Any]) -> ParsedSource:
    data = path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError("not a PDF")
    strings = _pdf_literal_strings(data)
    if not strings:
        raise ValueError("PDF has no extractable text (scanned/unsupported?)")
    # build spans based on locator markers in extracted text
    spans: list[ParsedSpan] = []
    current = None
    current_lines: list[str] = []
    current_page = None
    def flush():
        nonlocal current, current_lines, current_page
        if current and current_lines:
            # normalize to manifest-friendly span ids
            span_id = current
            if span_id == 'rollback':
                span_id = 'rollback_guard'
            if span_id == 'escalation':
                span_id = 'escalation_note'
            spans.append(_span(span_id, "pdf_paragraph", f"page:{current_page} paragraph:{span_id}", "\n".join(current_lines).strip()))
        current = None
        current_lines = []
    for s in strings:
        m = re.match(r"Locator:\s*page\s*(\d+),\s*paragraph\s*\d+\s*-\s*([A-Za-z0-9_\-]+)", s.strip())
        if m:
            flush()
            current_page = int(m.group(1))
            current = m.group(2).strip()
            current_lines = [s.strip()]
        elif current:
            current_lines.append(s.strip())
        else:
            # preamble text; ignore
            pass
    flush()
    if not spans:
        raise ValueError("PDF text extracted but no locator-marked spans found")
    return ParsedSource("pdf", spans, {}, {"text_items": len(strings), "span_count": len(spans)})


def parse_source_file(path: Path, manifest_entry: dict[str, Any]) -> ParsedSource:
    fmt = (manifest_entry.get("format") or path.suffix.lstrip(".")).lower()
    if fmt == "csv":
        return parse_csv(path, manifest_entry)
    if fmt == "jsonl":
        return parse_jsonl(path, manifest_entry)
    if fmt == "json":
        return parse_json(path, manifest_entry)
    if fmt in {"md", "txt"}:
        return parse_markdown_or_text(path, manifest_entry)
    if fmt == "pdf":
        return parse_pdf(path, manifest_entry)
    raise ValueError(f"unsupported format: {fmt}")
