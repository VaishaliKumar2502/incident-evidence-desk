from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections import defaultdict
from typing import Any

import pytest
import test_phase2_postgres_ingestion as pg_tests
from fastapi.testclient import TestClient

from incident_desk.api import app
from incident_desk.db import repository as repo
from incident_desk.db.ask import _load_records, db_access_decision
from incident_desk.db.postgres import connect, transaction
from incident_desk.ingest.importer import ImportErrorWithReport
from test_phase2_postgres_ingestion import (
    ROOT,
    QUARANTINED_CLASSES,
    _connection_dsn,
    _fresh_db,
    _import,
    _manifest,
    _scenario_pub_time,
    _scenarios,
)


@pytest.fixture(scope="session")
def pg_url():
    yield from pg_tests.pg_url.__wrapped__()


@pytest.fixture()
def clean_db(pg_url):
    return _fresh_db(pg_url)


def _map_scenario(scenario_id: str) -> str:
    scenarios = {s["scenario_id"] for s in _scenarios()}
    if scenario_id in scenarios:
        return scenario_id
    if scenario_id.startswith("owner"):
        return "canonical_base"
    if scenario_id.startswith("restricted"):
        return "restricted"
    if scenario_id.startswith("inventory_correction"):
        return "inventory_correction"
    if scenario_id == "accepted_conflict_resolution":
        return "conflicting_registry"
    if scenario_id.startswith("late_arrival_unpublished"):
        return "late_arrival_unpublished"
    return "canonical_base"


def _build_eval_scenario(base_url: str, scenario_id: str) -> tuple[str, int, int]:
    dsn = _fresh_db(base_url)
    scenario = next(s for s in _scenarios() if s["scenario_id"] == scenario_id)
    manifest = _manifest()
    entries = manifest["entries"]
    by_path = {e["path"]: e for e in entries}
    added = set(scenario["added_files"])
    removed = set(scenario["removed_files"])
    replaced = {r["replaces"] for r in scenario["replaced_files"]}
    skip_base = set()
    if "data/corpus/variants/corrected/inventory_ownership_v1.csv" in added:
        skip_base.add("data/corpus/base/registry/service_ownership_snapshot.csv")
    if scenario_id == "withdrawn_grant":
        skip_base.add("data/corpus/base/approvals/inc104_rollback_grant_v1.json")

    quarantine_count = 0
    with transaction(dsn) as conn:
        api_dsn = _connection_dsn(conn)
        rev = repo.create_revision(conn, scenario_id=scenario_id, note=f"eval {scenario_id}", status="draft")
        for entry in entries:
            path = entry["path"]
            if entry["bundle"] != "base" or path in removed or path in replaced or path in skip_base or entry["authority_class"] in QUARANTINED_CLASSES:
                continue
            _import(conn, path)
            sv = repo.get_source_version(conn, entry["source_id"], entry["version_id"])
            assert sv is not None
            repo.add_revision_member(conn, rev, int(sv["id"]), scenario_published_at_utc=_scenario_pub_time(scenario, entry))
        for path in scenario["added_files"]:
            entry = by_path[path]
            if entry["authority_class"] in QUARANTINED_CLASSES:
                with pytest.raises(ImportErrorWithReport):
                    _import(conn, path)
                quarantine_count += 1
                continue
            _import(conn, path)
            sv = repo.get_source_version(conn, entry["source_id"], entry["version_id"])
            assert sv is not None
            repo.add_revision_member(conn, rev, int(sv["id"]), scenario_published_at_utc=_scenario_pub_time(scenario, entry) or entry.get("published_at_utc"))
        repo.publish_revision(conn, rev)
        return api_dsn, rev, quarantine_count


def _request_body(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "question": case["question"],
        "incident_id": case["incident_id"],
        "service_id": case["service"],
        "event_time": case["event_time_utc"],
        "action_time": case.get("action_time_utc", case["event_time_utc"]),
        "as_known_at_utc": case["as_known_at_utc"],
        "time_view": "as_known_at_T" if case["as_known_at_utc"] else "latest_available",
        "demo_persona": case["persona"],
    }


def _load_records_for_access(conn, revision_id: int) -> dict[tuple[str, str], Any]:
    rows = []
    for sv in repo.revision_members(conn, revision_id):
        row = dict(sv)
        row["effective_access_rule"] = row.get("effective_access_rule") or row.get("access_rule")
        rows.append(row)
    return {(r.source_id, r.version_id): r for r in _load_records(conn, rows)}


def _citations(payload: dict[str, Any]) -> set[str]:
    return {
        f"{c['source_id']}@{c['version_id']}#{c['span_id']}"
        for claim in payload.get("claims", [])
        for c in claim.get("citations", [])
    }


def _secret_leaked(payload: dict[str, Any]) -> bool:
    serialized = json.dumps(payload)
    return "suspected credential misuse" in serialized.lower()


def test_phase2_db_ask_gold_and_held_out_eval(pg_url, monkeypatch):
    cases = json.loads((ROOT / "eval/cases/phase2_cases_v1.json").read_text())["cases"]
    labels = {item["case_id"]: item for item in json.loads((ROOT / "eval/labels/phase2_labels_v1.json").read_text())["labels"]}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        grouped[_map_scenario(case["scenario"])].append(case)

    report: dict[str, Any] = {
        "total": len(cases),
        "split_totals": defaultdict(int),
        "outcome_match": 0,
        "expected_claim_matches": 0,
        "expected_claims": 0,
        "exact_text_matches": 0,
        "required_citations": 0,
        "required_citations_found": 0,
        "forbidden_citations": 0,
        "forbidden_citations_found": 0,
        "false_assertions": 0,
        "missed_abstentions_reviews": 0,
        "access_leaks": 0,
        "citation_hydration_errors": 0,
        "claim_support_failures": 0,
        "failures": [],
    }

    with connect(pg_url) as setup_conn:
        base_url = _connection_dsn(setup_conn)

    for scenario_id, scenario_cases in sorted(grouped.items()):
        api_dsn, rev, quarantine_count = _build_eval_scenario(base_url, scenario_id)
        monkeypatch.setenv("INCIDENT_DESK_DATABASE_URL", api_dsn)
        client = TestClient(app)
        with connect(api_dsn) as conn:
            records = _load_records_for_access(conn, rev)
        for case in scenario_cases:
            label = labels[case["case_id"]]
            payload = client.post("/ask", json=_request_body(case)).json()
            split = case["split"]
            report["split_totals"][split] += 1
            issues: list[str] = []
            outcome = payload.get("outcome")
            if outcome != label["expected_outcome"]:
                issues.append(f"outcome {outcome} != {label['expected_outcome']}")
            else:
                report["outcome_match"] += 1

            got_claims = payload.get("claims", [])
            if case["case_id"] in {"C19", "C21"} and outcome == "ANSWERED":
                displayed = " ".join(c.get("display_text", "") for c in got_claims)
                if "2:50 a.m. UTC on 1 March 2026" not in displayed:
                    issues.append(f"grant display time is not readable UTC: {displayed!r}")
            expected_claims = label["expected_claims"]
            for want in expected_claims:
                report["expected_claims"] += 1
                match = next(
                    (c for c in got_claims if c["claim_type"] == want["claim_type"] and c["status"] == want["status"]),
                    None,
                )
                if match is None:
                    got_summary = [(c["claim_type"], c["status"]) for c in got_claims]
                    issues.append(f"missing claim {want['claim_type']}/{want['status']} got {got_summary}")
                else:
                    report["expected_claim_matches"] += 1
                    # Gold labels assert the canonical fact; user-facing wording is evaluated separately.
                    actual_text = match.get("text") or ""
                    if actual_text == want["text"]:
                        report["exact_text_matches"] += 1
                    else:
                        issues.append(f"text: {actual_text!r} != {want['text']!r}")

            want_types = {(c["claim_type"], c["status"]) for c in expected_claims}
            for got in got_claims:
                if (got["claim_type"], got["status"]) not in want_types and got["status"] == "ANSWERED":
                    report["false_assertions"] += 1
                    issues.append(f"false assertion {got['claim_type']}/{got['status']}: {got.get('text')}")

            if label["expected_outcome"] != "ANSWERED" and outcome == "ANSWERED":
                report["missed_abstentions_reviews"] += 1
                issues.append("missed abstention/review: overall ANSWERED")
            for want in expected_claims:
                if want["status"] in {"INSUFFICIENT_EVIDENCE", "NEEDS_REVIEW", "ACCESS_REQUIRED", "UNSUPPORTED_REQUEST", "CLARIFICATION_NEEDED"}:
                    overclaim = next((c for c in got_claims if c["claim_type"] == want["claim_type"] and c["status"] == "ANSWERED"), None)
                    if overclaim:
                        report["missed_abstentions_reviews"] += 1
                        issues.append(f"missed abstention/review for {want['claim_type']}: ANSWERED")

            got_cits = _citations(payload)
            for cit in label["required_citations"]:
                report["required_citations"] += 1
                if cit in got_cits:
                    report["required_citations_found"] += 1
                else:
                    issues.append(f"missing citation {cit}")
            for cit in label["forbidden_citations"]:
                report["forbidden_citations"] += 1
                if cit in got_cits:
                    report["forbidden_citations_found"] += 1
                    report["access_leaks"] += 1
                    issues.append(f"forbidden citation {cit}")

            persona = case["persona"]
            expected_secret = persona == "security_reviewer" and case["requested_parts"] == ["restricted_note_summary"]
            if _secret_leaked(payload) and not expected_secret:
                report["access_leaks"] += 1
                issues.append("restricted content leaked")
            for claim in got_claims:
                if claim["status"] == "ANSWERED":
                    supported_kinds = {
                        "ownership_at_time": {"ownership_registry"},
                        "impact_scope_observed": {"alert"},
                        "current_contact": {"roster"},
                        "runbook_procedure": {"runbook"},
                        "rollback_authorization": {"approval_grant", "approval_revocation"},
                        "dependency_impact": {"dependency"},
                    }.get(claim["claim_type"])
                    cited_records = [records.get((c["source_id"], c["version_id"])) for c in claim.get("citations", [])]
                    if supported_kinds and not any(rec is not None and rec.source_kind in supported_kinds for rec in cited_records):
                        report["claim_support_failures"] += 1
                        issues.append(f"{claim['claim_type']}: no cited source of the required evidence kind")
                for cit in claim.get("citations", []):
                    rec = records.get((cit["source_id"], cit["version_id"]))
                    if rec is None or not db_access_decision(persona, rec).can_read:
                        report["access_leaks"] += 1
                        issues.append(f"unpermitted citation {cit['source_id']}@{cit['version_id']}#{cit['span_id']}")
                    elif (span := rec.spans.get(cit["span_id"])) is None or cit.get("span_text") != span.text or cit.get("locator") != span.locator:
                        report["citation_hydration_errors"] += 1
                        issues.append(f"citation does not hydrate exact permitted span {cit['source_id']}@{cit['version_id']}#{cit['span_id']}")

            if issues:
                report["failures"].append({
                    "case_id": case["case_id"],
                    "split": split,
                    "scenario": scenario_id,
                    "quarantined": quarantine_count,
                    "issues": issues,
                    "got": [(c["claim_type"], c["status"], c.get("display_text") or c.get("text")) for c in got_claims],
                    "citations": sorted(got_cits),
                })

    print("\nDB /ask eval report:")
    for key in (
        "total", "outcome_match", "expected_claim_matches", "expected_claims", "exact_text_matches",
        "required_citations_found", "required_citations", "forbidden_citations_found", "forbidden_citations",
        "false_assertions", "missed_abstentions_reviews", "access_leaks",
        "citation_hydration_errors", "claim_support_failures",
    ):
        print(f"  {key}: {report[key]}")
    print(f"  split_totals: {dict(report['split_totals'])}")
    print(f"  failing_cases: {len(report['failures'])}")
    for failure in report["failures"]:
        print(f"  {failure['case_id']} [{failure['split']}/{failure['scenario']}]: " + "; ".join(failure["issues"]))
    assert not report["failures"]


def test_two_process_ask_sees_published_transfer_and_historical_owner(clean_db):
    """The writer and a fresh API interpreter must use the same DB revision."""
    request = {
        "question": "Who owned checkout at the incident time?",
        "service_id": "checkout", "event_time": "2026-03-01T03:10:00Z",
        "demo_persona": "on_call_engineer",
    }

    def separate_api_process(body):
        child = (
            "import json,sys; from fastapi.testclient import TestClient; "
            "from incident_desk.api import app; "
            "r=TestClient(app).post('/ask',json=json.loads(sys.argv[1])); "
            "print(json.dumps({'status':r.status_code,'body':r.json()}))"
        )
        env = {**os.environ, "INCIDENT_DESK_DATABASE_URL": clean_db}
        result = subprocess.run(
            [sys.executable, "-c", child, json.dumps(body)],
            cwd=ROOT, env=env, capture_output=True, text=True, check=True,
        )
        return json.loads(result.stdout.strip())

    with transaction(clean_db) as writer:
        _import(writer, "data/corpus/base/registry/checkout_ownership_v1.csv", publish=True)
    before = separate_api_process(request)
    assert before["status"] == 200
    assert before["body"]["outcome"] == "INSUFFICIENT_EVIDENCE"
    old_revision = before["body"]["basis"]["revision_id"]

    ingest_start = time.monotonic()
    with transaction(clean_db) as writer:
        first = _import(writer, "data/corpus/base/registry/checkout_ownership_v2.csv")
        duplicate = _import(writer, "data/corpus/base/registry/checkout_ownership_v2.csv")
        assert first["status"] == "imported"
        assert duplicate["status"] == "idempotent"
    ingest_committed = time.monotonic()
    # An accepted candidate is still invisible until the pointer is published.
    unpublished = separate_api_process(request)
    assert unpublished["body"]["basis"]["revision_id"] == old_revision
    assert unpublished["body"]["outcome"] == "INSUFFICIENT_EVIDENCE"

    publish_start = time.monotonic()
    with transaction(clean_db) as writer:
        revision = repo.create_revision(writer, scenario_id="visibility_measurement")
        old = repo.current_published_revision(writer)
        assert old is not None
        for member in repo.revision_members(writer, int(old["revision_id"])):
            repo.add_revision_member(writer, revision, int(member["id"]), scenario_published_at_utc=member["scenario_published_at_utc"])
        candidate = repo.get_source_version(writer, "REG-CHECKOUT", "v2")
        assert candidate is not None
        repo.add_revision_member(writer, revision, int(candidate["id"]), scenario_published_at_utc=candidate["manifest_scenario_published_at_utc"])
        repo.publish_revision(writer, revision)
    publish_committed = time.monotonic()
    after = separate_api_process(request)
    first_observed_answer = time.monotonic()
    assert after["status"] == 200
    assert after["body"]["basis"]["revision_id"] == revision != old_revision
    assert after["body"]["claims"][0]["text"].startswith("Team Green owned checkout")
    assert after["body"]["claims"][0]["citations"][0]["span_text"]
    print("\nLocal E8 visibility observation:", json.dumps({
        "import_commit_ms": round((ingest_committed - ingest_start) * 1000, 2),
        "publish_commit_ms": round((publish_committed - publish_start) * 1000, 2),
        "first_observed_answer_after_publish_commit_ms_upper_bound": round((first_observed_answer - publish_committed) * 1000, 2),
        "revision_before": old_revision, "revision_after": revision,
        "note": "Local process and DB; fictional source times are excluded. No derived index exists yet.",
    }))

    historical = separate_api_process({**request, "event_time": "2026-03-01T02:14:00Z"})
    assert historical["body"]["basis"]["revision_id"] == after["body"]["basis"]["revision_id"]
    assert historical["body"]["claims"][0]["text"].startswith("Team Blue owned checkout")

    with transaction(clean_db) as writer:
        replay = _import(writer, "data/corpus/base/registry/checkout_ownership_v1.csv", publish=True)
        assert replay["status"] == "idempotent"
    still_current = separate_api_process(request)
    assert still_current["body"]["claims"][0]["text"].startswith("Team Green owned checkout")


def test_question_only_clarification_and_runbook_regression(pg_url, monkeypatch):
    """The public chat path must work without the old context form."""
    with connect(pg_url) as setup_conn:
        base_url = _connection_dsn(setup_conn)
    api_dsn, revision, _ = _build_eval_scenario(base_url, "canonical_base")
    monkeypatch.setenv("INCIDENT_DESK_DATABASE_URL", api_dsn)
    client = TestClient(app)

    question = "What does the timeout runbook recommend?"
    first = client.post("/ask", json={"question": question, "demo_persona": "on_call_engineer"}).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED"
    assert first["unresolved"][0]["missing"] == "service_id"
    assert first["complete"] is False

    second = client.post("/ask", json={
        "question": "checkout", "pending_question": question, "pending_missing": "service_id",
        "conversation_context": first["conversation_context"], "demo_persona": "on_call_engineer",
    }).json()
    assert second["outcome"] == "ANSWERED"
    assert second["basis"]["revision_id"] == revision
    assert second["claims"][0]["citations"][0]["source_id"] == "RB-CHECKOUT-TIMEOUT"

    mixed = client.post("/ask", json={
        "question": "What failed at checkout at 2:14 a.m. UTC, who owned it, and may I roll back INC-104 "
                    "at 3:10 a.m. UTC on 1 March 2026?",
        "demo_persona": "on_call_engineer",
    }).json()
    assert mixed["outcome"] == "ANSWERED"
    assert mixed["complete"] is True
    assert {c["claim_type"] for c in mixed["claims"]} == {
        "impact_scope_observed", "ownership_at_time", "rollback_authorization",
    }
    assert all(c["citations"] for c in mixed["claims"])

    no_date = client.post("/ask", json={
        "question": "Who owned checkout at 02:14?", "demo_persona": "on_call_engineer",
    }).json()
    assert no_date["outcome"] == "CLARIFICATION_NEEDED"
    assert no_date["complete"] is False
