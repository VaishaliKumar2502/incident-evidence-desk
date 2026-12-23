from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(path: str):
    return json.loads((ROOT / path).read_text())


def test_phase2_eval_script_passes():
    proc = subprocess.run(
        [sys.executable, "scripts/check_phase2_eval.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "ok cases=" in proc.stdout


def test_manifest_check_script_passes():
    proc = subprocess.run(
        [sys.executable, "scripts/check_corpus_manifest.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "manifest ok:" in proc.stdout


def test_delayed_arrival_case_does_not_cite_future_or_blue_as_owner():
    cases = {c["case_id"]: c for c in _load("eval/cases/phase2_cases_v1.json")["cases"]}
    c = cases["C08"]
    assert c["expected_outcome"] == "INSUFFICIENT_EVIDENCE"
    assert "REG-CHECKOUT@v2#owner_row" in c["forbidden_citations"]
    assert "REG-CHECKOUT@v1#owner_row" not in c["required_citations"]
    assert not c["required_citations"]
    text = " ".join(claim["text"] for claim in c["expected_claims"])
    assert "03:00:00Z" in text
    assert "03:05:30Z" in text


def test_restricted_cases_split_no_discover_discover_only_readable():
    cases = {c["case_id"]: c for c in _load("eval/cases/phase2_cases_v1.json")["cases"]}
    no_disc = cases["C34"]
    disc_only = cases["C33"]
    readable = cases["C46"]
    assert no_disc["persona"] == "no_discover"
    assert no_disc["expected_outcome"] == "INSUFFICIENT_EVIDENCE"
    assert no_disc["required_citations"] == []
    assert no_disc["forbidden_citations"] == []
    assert disc_only["persona"] == "discover_only"
    assert disc_only["expected_outcome"] == "ACCESS_REQUIRED"
    assert disc_only["required_citations"] == []
    assert readable["persona"] == "security_reviewer"
    assert readable["expected_outcome"] == "ANSWERED"
    assert "NOTE-INC104-RESTRICTED@v1#summary" in readable["required_citations"]


def test_conflicting_and_withdrawn_wrong_scope_cases():
    cases = {c["case_id"]: c for c in _load("eval/cases/phase2_cases_v1.json")["cases"]}
    conflict = cases["C36"]
    withdrawn = cases["C24"]
    wrong = cases["C23"]
    assert conflict["expected_outcome"] == "NEEDS_REVIEW"
    assert set(conflict["required_citations"]) == {
        "REG-CHECKOUT-CONFLICT@v2a#owner_row",
        "REG-CHECKOUT-CONFLICT@v2b#owner_row",
    }
    assert withdrawn["expected_outcome"] == "ANSWERED"
    assert "APR-INC104-ROLLBACK-REV@v1#revocation" in withdrawn["required_citations"]
    assert "APR-INC104-ROLLBACK@v1#grant" in withdrawn["forbidden_citations"]
    assert wrong["expected_outcome"] == "INSUFFICIENT_EVIDENCE"
    assert wrong["required_citations"] == []
    assert "APR-INC200-CACHE-PURGE@v1#grant" in wrong["forbidden_citations"]


def test_pdf_extractor_reads_real_text_and_locators():
    # validate via script helper behavior (pdftotext or fallback)
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_phase2_eval as chk  # type: ignore

    text = chk.extract_pdf_text(ROOT / "data/corpus/base/runbooks/checkout_timeout_v3.pdf")
    assert "Locator: page 1, paragraph 1 - diagnostics" in text
    assert "Locator: page 2, paragraph 1 - escalation note" in text
    assert "Runbook guidance does not grant incident-specific approval." in text
