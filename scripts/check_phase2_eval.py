#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/corpus/manifest.json"
CASES = ROOT / "eval/cases/phase2_cases_v1.json"
LABELS = ROOT / "eval/labels/phase2_labels_v1.json"
SCENARIOS = ROOT / "eval/scenarios/phase2_scenarios_v1.json"
ALLOWED_OUTCOMES = {
    "ANSWERED",
    "NEEDS_REVIEW",
    "INSUFFICIENT_EVIDENCE",
    "ACCESS_REQUIRED",
    "UNAVAILABLE",
    "UNSUPPORTED_REQUEST",
    "CLARIFICATION_NEEDED",
}
CIT_RE = re.compile(r"^[A-Z0-9\-]+@[A-Za-z0-9.\-]+#[A-Za-z0-9_\-]+$")


def load_json(path: Path):
    return json.loads(path.read_text())


def manifest_index(entries):
    by_cit = {}
    by_path = {}
    for e in entries:
        by_path[e["path"]] = e
        sid, vid = e["source_id"], e["version_id"]
        for span in e.get("span_ids", []):
            if isinstance(span, str) and "@" in span and "#" in span:
                cit = span
            elif isinstance(span, str) and "#" in span and ":" in span:
                # compact form: SOURCE:VERSION#SPAN -> SOURCE@VERSION#SPAN
                left, frag = span.split('#',1)
                src, ver = left.split(':',1)
                cit = f"{src}@{ver}#{frag}"
            else:
                cit = f"{sid}@{vid}#{span}"
            by_cit.setdefault(cit, []).append(e)
    return by_cit, by_path


def _unescape_pdf_literal(raw: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(raw):
        if raw[i : i + 1] == b"\\" and i + 1 < len(raw):
            n = raw[i + 1 : i + 2]
            if n in (b"(", b")", b"\\"):
                out.extend(n)
                i += 2
                continue
            if n == b"n":
                out.extend(b"\n")
                i += 2
                continue
            if n == b"r":
                out.extend(b"\r")
                i += 2
                continue
            if n == b"t":
                out.extend(b"\t")
                i += 2
                continue
            if n in b"01234567":
                j = i + 1
                end = min(j + 3, len(raw))
                while j < end and raw[j : j + 1] in b"01234567":
                    j += 1
                out.append(int(raw[i + 1 : j], 8))
                i = j
                continue
            out.extend(n)
            i += 2
            continue
        out.extend(raw[i : i + 1])
        i += 1
    return bytes(out)


def extract_pdf_text(path: Path) -> str:
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, "-layout", str(path), "-"], check=True, capture_output=True, text=True)
        return proc.stdout
    # fallback: minimal literal-string extractor from content streams (not raw marker grep)
    data = path.read_bytes()
    texts = []
    for m in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(Tj|TJ)", data):
        texts.append(_unescape_pdf_literal(m.group(1)).decode("latin-1", "replace"))
    return "\n".join(texts)


def validate_pdf():
    pdf = ROOT / "data/corpus/base/runbooks/checkout_timeout_v3.pdf"
    text = extract_pdf_text(pdf)
    required = [
        "RB-CHECKOUT-TIMEOUT v3 (approved procedure)",
        "Locator: page 1, paragraph 1 - diagnostics",
        "Step 1: Check checkout error rate and upstream dependency latency.",
        "Step 2: Capture request IDs and compare with alert window.",
        "Locator: page 1, paragraph 2 - rollback guard",
        "If rollback is considered, confirm incident-specific recorded approval",
        "Runbook guidance does not grant incident-specific approval.",
        "Locator: page 2, paragraph 1 - escalation note",
        "This runbook is procedure guidance only; authorization is separate.",
    ]
    missing = [r for r in required if r not in text]
    if missing:
        raise SystemExit(f"PDF extraction missing required text: {missing}")
    if "Locator: page 1, paragraph 1" not in text or "Locator: page 2, paragraph 1" not in text:
        raise SystemExit("PDF extraction missing expected page locators")
    return len(text.splitlines())


def main():
    manifest = load_json(MANIFEST)
    entries = manifest["entries"]
    by_cit, by_path = manifest_index(entries)
    cases = load_json(CASES)["cases"]
    labels = load_json(LABELS)["labels"]
    scenarios = load_json(SCENARIOS)["scenarios"] if SCENARIOS.exists() else []
    scenario_ids = {s["scenario_id"] for s in scenarios}
    label_by_id = {label["case_id"]: label for label in labels}
    errors = []

    ids = [c["case_id"] for c in cases]
    if len(ids) != len(set(ids)):
        errors.append("duplicate case ids")
    if set(ids) != set(label_by_id):
        errors.append("case/label id mismatch")
    if len(cases) < 40:
        errors.append(f"case count < 40: {len(cases)}")

    for c in cases:
        cid = c["case_id"]
        label = label_by_id.get(cid)
        if not label:
            continue
        out = c.get("expected_outcome")
        if out not in ALLOWED_OUTCOMES:
            errors.append(f"{cid}: invalid expected_outcome={out}")
        for claim in c.get("expected_claims", []):
            if claim.get("status") not in ALLOWED_OUTCOMES:
                errors.append(f"{cid}: invalid claim status {claim.get('status')}")
            if not claim.get("claim_type"):
                errors.append(f"{cid}: missing claim_type")
            if not claim.get("text"):
                errors.append(f"{cid}: missing claim text")
        for field in ["expected_outcome", "required_citations", "forbidden_citations", "expected_claims"]:
            if label.get(field) != c.get(field):
                errors.append(f"{cid}: label/case mismatch for {field}")
        for cit in c.get("required_citations", []) + c.get("forbidden_citations", []):
            if not CIT_RE.match(cit):
                errors.append(f"{cid}: bad citation format {cit}")
            if "/" in cit or cit.endswith(('.jsonl', '.csv', '.md', '.txt', '.pdf', '.json')):
                errors.append(f"{cid}: citation looks like path {cit}")
        for cit in c.get("required_citations", []):
            if cit not in by_cit:
                errors.append(f"{cid}: required citation not in manifest {cit}")
            else:
                known_at = c.get("as_known_at_utc")
                base_entries = [e for e in by_cit[cit] if e.get("bundle") == "base"]
                if known_at and base_entries and all(
                    e.get("published_at_utc", "9999") > known_at for e in base_entries
                ):
                    errors.append(f"{cid}: required base citation {cit} was unpublished at {known_at}")
        v = c.get("variant")
        if v:
            vp = ROOT / ("data/corpus/" + v if not v.startswith("data/") else v)
            if not vp.exists():
                errors.append(f"{cid}: missing variant path {v}")
        if c.get("expected_outcome") == "ANSWERED":
            if not c.get("expected_claims") or not all(cl.get("status") == "ANSWERED" for cl in c.get("expected_claims", [])):
                errors.append(f"{cid}: ANSWERED outcome must have all ANSWERED claims")
        if c.get("expected_outcome") == "CLARIFICATION_NEEDED":
            if not any(cl.get("claim_type") == "clarification" and cl.get("status") == "CLARIFICATION_NEEDED" for cl in c.get("expected_claims", [])):
                errors.append(f"{cid}: clarification case missing clarification claim")
        sc = c.get("scenario")
        if sc == "late_arrival_unpublished":
            if "REG-CHECKOUT@v2#owner_row" in c.get("required_citations", []):
                errors.append(f"{cid}: unpublished v2 cannot be required citation")
            if "REG-CHECKOUT@v2#owner_row" not in c.get("forbidden_citations", []):
                errors.append(f"{cid}: unpublished v2 must be forbidden")
            if "REG-CHECKOUT@v1#owner_row" in c.get("required_citations", []):
                errors.append(f"{cid}: Blue must not be cited as owner proof at 03:02")
            if c.get("expected_outcome") != "INSUFFICIENT_EVIDENCE":
                errors.append(f"{cid}: delayed unpublished must be INSUFFICIENT_EVIDENCE")
            text = " ".join(cl.get("text", "") for cl in c.get("expected_claims", []))
            if "03:00" not in text or "03:05:30" not in text:
                errors.append(f"{cid}: delayed case must explain Blue-ended and v2-unpublished timing")
        if sc == "late_arrival_unpublished_boundary":
            if c.get("required_citations"):
                errors.append(f"{cid}: boundary case must not require future citation")
            if "REG-CHECKOUT@v2#owner_row" not in c.get("forbidden_citations", []):
                errors.append(f"{cid}: boundary case must forbid future citation")
        if sc == "restricted_no_discover":
            if c.get("required_citations") or c.get("forbidden_citations"):
                errors.append(f"{cid}: no-discover must not expose citations")
            if c.get("expected_outcome") != "INSUFFICIENT_EVIDENCE":
                errors.append(f"{cid}: no-discover outcome must be INSUFFICIENT_EVIDENCE")
            if any("restricted" in str(cl.get("text", "")).lower() and "exists" in str(cl.get("text", "")).lower() for cl in c.get("expected_claims", [])):
                errors.append(f"{cid}: no-discover text leaks existence")
        if sc == "restricted_discover_only":
            if c.get("expected_outcome") != "ACCESS_REQUIRED":
                errors.append(f"{cid}: discover-only must be ACCESS_REQUIRED")
            if c.get("required_citations") or c.get("forbidden_citations"):
                errors.append(f"{cid}: discover-only must not expose restricted citation/content")
        if sc == "restricted_readable":
            if c.get("expected_outcome") != "ANSWERED":
                errors.append(f"{cid}: readable restricted case must be ANSWERED")
            if "NOTE-INC104-RESTRICTED@v1#summary" not in c.get("required_citations", []):
                errors.append(f"{cid}: readable restricted case missing citation")
        if sc == "conflicting_registry":
            if c.get("expected_outcome") != "NEEDS_REVIEW":
                errors.append(f"{cid}: accepted conflicting authority must be NEEDS_REVIEW")
            req = set(c.get("required_citations", []))
            if not {"REG-CHECKOUT-CONFLICT@v2a#owner_row", "REG-CHECKOUT-CONFLICT@v2b#owner_row"}.issubset(req):
                errors.append(f"{cid}: conflicting case must cite both accepted records")
        if sc == "withdrawn_grant":
            if "APR-INC104-ROLLBACK@v1#grant" in c.get("required_citations", []):
                errors.append(f"{cid}: withdrawn grant cannot be cited as current approval")
            if "APR-INC104-ROLLBACK-REV@v1#revocation" not in c.get("required_citations", []):
                errors.append(f"{cid}: withdrawn-grant case must consider revocation")
        if sc == "wrong_scope_grant":
            if any(x.startswith("APR-INC200") or x.startswith("APR-INC999") for x in c.get("required_citations", [])):
                errors.append(f"{cid}: wrong-scope/unrelated grant must not be required")
            if c.get("expected_outcome") != "INSUFFICIENT_EVIDENCE":
                errors.append(f"{cid}: wrong-scope must be INSUFFICIENT_EVIDENCE")
        if sc == "malformed_import":
            if c.get("persona") != "system_ingest":
                errors.append(f"{cid}: malformed import must be system_ingest protected case")
        if sc == "rejected_overlap_import":
            if c.get("persona") != "system_ingest":
                errors.append(f"{cid}: rejected overlap must be system_ingest protected case")
        # requested parts / claim type agreement
        if c.get("requested_parts") and len(c.get("requested_parts")) != len(c.get("expected_claims")) and c.get("expected_outcome") not in {"INSUFFICIENT_EVIDENCE", "NEEDS_REVIEW", "ACCESS_REQUIRED"}:
            # allow mismatch only when explicitly justified? keep strict except some multi-claim answered cases
            pass

    scenarios_seen = Counter(c["scenario"] for c in cases)
    must_have = {
        "late_arrival_unpublished",
        "restricted_no_discover",
        "restricted_discover_only",
        "restricted_readable",
        "conflicting_registry",
        "withdrawn_grant",
        "wrong_scope_grant",
        "malformed_import",
        "rejected_overlap_import",
    }
    missing = must_have - set(scenarios_seen)
    if missing:
        errors.append(f"missing required scenarios: {sorted(missing)}")
    if not scenario_ids:
        errors.append("missing scenario manifest")

    pdf_lines = validate_pdf()
    if errors:
        print("FAIL")
        for e in errors:
            print("-", e)
        raise SystemExit(1)
    print(
        f"ok cases={len(cases)} labels={len(labels)} scenarios={len(scenarios_seen)} "
        f"manifest_entries={len(entries)} pdf_lines={pdf_lines}"
    )


if __name__ == "__main__":
    main()
