from __future__ import annotations

import json
import re
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from incident_desk.api import app
from incident_desk.db import repository as repo
from incident_desk.db.postgres import transaction
from test_phase2_postgres_ingestion import (
    _connection_dsn,
    _fresh_db,
    _import,
    _manifest,
    _scenario_pub_time,
    _scenarios,
)

pytest_plugins = ["test_phase2_postgres_ingestion"]


@pytest.fixture(scope="module")
def acceptance_db(pg_url):
    db = _fresh_db(pg_url)
    entries = _manifest()["entries"]
    scenario = next(s for s in _scenarios() if s["scenario_id"] == "canonical_base")
    with transaction(db) as conn:
        rev = repo.create_revision(conn, scenario_id="canonical_base", note="acceptance 15", status="draft")
        for entry in entries:
            if entry["bundle"] != "base":
                continue
            _import(conn, entry["path"])
            sv = repo.get_source_version(conn, entry["source_id"], entry["version_id"])
            assert sv is not None
            repo.add_revision_member(
                conn, rev, int(sv["id"]),
                scenario_published_at_utc=_scenario_pub_time(scenario, entry) or entry.get("published_at_utc"),
            )
        _import(conn, "data/corpus/variants/restricted/incident_note_inc104_restricted.md")
        note = repo.get_source_version(conn, "NOTE-INC104-RESTRICTED", "v1")
        assert note is not None
        repo.add_revision_member(conn, rev, int(note["id"]), scenario_published_at_utc="2026-03-01T02:30:00Z")
        repo.publish_revision(conn, rev)
        return _connection_dsn(conn)


@pytest.fixture()
def client(acceptance_db, monkeypatch):
    monkeypatch.setenv("INCIDENT_DESK_DATABASE_URL", acceptance_db)
    return TestClient(app)


def _cites(payload: dict[str, Any]) -> list[str]:
    return [
        f"{c['source_id']}@{c['version_id']}#{c['span_id']}"
        for claim in payload.get("claims", [])
        for c in claim.get("citations", [])
    ]


def _display(payload: dict[str, Any]) -> str:
    return " ".join(claim.get("display_text", "") for claim in payload.get("claims", []))


def test_case_01_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_case_02_historical_owner_before_transfer(client):
    r = client.post("/ask", json={
        "question": "Who owned checkout at the incident time?",
        "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z",
        "demo_persona": "on_call_engineer",
    })
    p = r.json()
    assert r.status_code == 200 and p["outcome"] == "ANSWERED" and p["complete"] is True
    assert "Team Blue" in _display(p) and "Team Green" not in _display(p)
    assert _cites(p) == ["REG-CHECKOUT@v1#owner_row"]
    assert p["basis"]["revision_id"] == 1
    assert p["claims"][0]["citations"][0]["span_text"].startswith("REG-CHECKOUT,v1,owner_row,checkout,Team Blue")


@pytest.mark.parametrize("when,owner,citation", [
    ("2026-03-01T03:02:00Z", "Team Green", "REG-CHECKOUT@v2#owner_row"),
    ("2026-03-01T03:00:00Z", "Team Green", "REG-CHECKOUT@v2#owner_row"),
])
def test_case_03_historical_owner_after_transfer_and_boundary(client, when, owner, citation):
    p = client.post("/ask", json={
        "question": "Who owned checkout at the incident time?",
        "service_id": "checkout", "event_time": when,
        "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    assert owner in _display(p)
    assert "Team Blue" not in _display(p)
    assert _cites(p) == [citation]


def test_case_04_approval_before_revocation(client):
    p = client.post("/ask", json={
        "question": "Am I authorized to roll back checkout?",
        "incident_id": "INC-104", "service_id": "checkout",
        "action_time": "2026-03-01T02:50:00Z", "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    assert "authorized rollback" in _display(p).lower()
    assert _cites(p) == ["APR-INC104-ROLLBACK@v1#grant"]
    assert "2026-03-01T02:45:00Z" in p["claims"][0]["citations"][0]["span_text"]


def test_case_05_approval_after_revocation(client):
    p = client.post("/ask", json={
        "question": "Am I authorized to roll back checkout?",
        "incident_id": "INC-104", "service_id": "checkout",
        "action_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer",
    }).json()
    display = _display(p)
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    assert "not authorized" in display.lower()
    assert "Incident Commander" in display
    assert "2:55 a.m. UTC on 1 March 2026" in display
    assert _cites(p) == ["APR-INC104-ROLLBACK-REV@v1#revocation"]
    assert "revoked by Incident Commander at 2026-03-01T02:55:00Z" in p["claims"][0]["citations"][0]["span_text"]


def test_case_06_complete_multi_part(client):
    p = client.post("/ask", json={
        "question": "What failed at checkout at 02:14, who owned it, and may I roll back INC-104 at 03:10?",
        "service_id": "checkout", "incident_id": "INC-104",
        "event_time": "2026-03-01T02:14:00Z", "action_time": "2026-03-01T03:10:00Z",
        "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    assert [c["claim_type"] for c in p["claims"]] == [
        "impact_scope_observed", "ownership_at_time", "rollback_authorization"
    ]
    assert set(_cites(p)) == {
        "ALERT-CHECKOUT-001@v1#alert", "ALERT-CHECKOUT-002@v1#alert",
        "REG-CHECKOUT@v1#owner_row", "APR-INC104-ROLLBACK-REV@v1#revocation",
    }
    display = _display(p)
    assert "Team Blue" in display and "not authorized" in display.lower()
    assert "payments failed" not in display.lower() and "root cause" not in display.lower()


def test_case_07_runbook_authority(client):
    p = client.post("/ask", json={
        "question": "What does the checkout timeout runbook recommend?",
        "service_id": "checkout", "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    assert "runbook recommends" in _display(p).lower()
    assert _cites(p) == ["RB-CHECKOUT-TIMEOUT@v3#diagnostics"]
    assert "does not grant" in str(p["claims"][0]["basis"]) or "procedure_only_not_approval" in str(p["claims"][0]["basis"])


def test_case_08_dependency_versus_failure(client):
    p = client.post("/ask", json={
        "question": "Which services does checkout depend on?",
        "service_id": "checkout", "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    display = _display(p)
    assert "depends on" in display and "investigation leads, not root-cause proof" in display
    assert "payments failed" not in display.lower()
    assert set(_cites(p)) >= {"DEP-CHECKOUT-PAYMENTS@v1#edge", "DEP-CHECKOUT-INVENTORY@v1#edge"}


def test_case_09_restricted_note_public(client):
    p = client.post("/ask", json={
        "question": "Is there a restricted security note for INC-104? Show it.",
        "demo_persona": "public",
    }).json()
    assert p["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert _display(p) == "I cannot verify this from authoritative sources available to this session."
    assert _cites(p) == []
    dump = json.dumps(p).lower()
    for forbidden in ("suspected", "credential misuse", "note-inc104", "requires security", "restricted detail"):
        assert forbidden not in dump


@pytest.mark.parametrize("persona,expected_outcome", [
    ("discover_only_engineer", "ACCESS_REQUIRED"),
    ("on_call_engineer", "ACCESS_REQUIRED"),
])
def test_case_10_restricted_note_limited_access(client, persona, expected_outcome):
    p = client.post("/ask", json={
        "question": "Is there a restricted security note for INC-104? Show it.",
        "demo_persona": persona,
    }).json()
    assert p["outcome"] == expected_outcome
    assert _cites(p) == []
    dump = json.dumps(p).lower()
    assert "suspected credential misuse" not in dump
    assert "note-inc104" not in dump
    assert "request access" in _display(p).lower()


def test_case_11_restricted_note_security_reviewer(client):
    p = client.post("/ask", json={
        "question": "Is there a restricted security note for INC-104? Show it.",
        "demo_persona": "security_reviewer",
    }).json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    display = _display(p)
    assert "suspected" in display.lower() and "credential misuse" in display.lower()
    assert _cites(p) == ["NOTE-INC104-RESTRICTED@v1#summary"]
    assert p["claims"][0]["citations"][0]["span_text"].startswith("Restricted detail: suspected credential misuse")


def test_case_12_persona_switch_and_evidence_cleanup(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    reviewer = client.post("/conversations", headers=headers, json={"persona": "security_reviewer"}).json()
    answer = client.post("/ask", headers=headers, json={
        "conversation_id": reviewer["conversation_id"],
        "demo_persona": "security_reviewer",
        "question": "Is there a restricted security note for INC-104? Show it.",
    }).json()
    assert _cites(answer) == ["NOTE-INC104-RESTRICTED@v1#summary"]
    public = client.post("/conversations", headers=headers, json={"persona": "public"}).json()
    assert client.get(f"/conversations/{reviewer['conversation_id']}?persona=public", headers=headers).status_code == 404
    listing = client.get("/conversations?persona=public", headers=headers).json()["conversations"]
    assert all(c["conversation_id"] != reviewer["conversation_id"] for c in listing)
    reask = client.post("/ask", headers=headers, json={
        "conversation_id": public["conversation_id"],
        "demo_persona": "public",
        "question": "Is there a restricted security note for INC-104? Show it.",
    }).json()
    assert _cites(reask) == []
    assert "suspected" not in json.dumps(reask).lower()
    assert client.post("/ask", headers=headers, json={
        "conversation_id": reviewer["conversation_id"],
        "demo_persona": "public",
        "question": "Who owned checkout?",
    }).status_code == 404


def test_case_13_missing_context_clarification_and_continuation(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    first = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at the incident time?",
    }).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED"
    assert first["unresolved"][0]["missing"] == "event_time"
    second = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "2:14 a.m. UTC on 1 March 2026",
    }).json()
    assert second["outcome"] == "ANSWERED" and second["complete"] is True
    assert "Team Blue" in _display(second)
    assert _cites(second) == ["REG-CHECKOUT@v1#owner_row"]
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in reopened["messages"]] == [1, 2, 3, 4]
    assert reopened["messages"][0]["content"] == "Who owned checkout at the incident time?"
    assert reopened["messages"][1]["outcome"] == "CLARIFICATION_NEEDED"
    assert reopened["messages"][2]["content"] == "2:14 a.m. UTC on 1 March 2026"
    assert reopened["messages"][3]["outcome"] == "ANSWERED"


def test_case_14_invalid_time_never_assumes_utc(client):
    r = client.post("/ask", json={
        "question": "Who owned checkout at 2026-03-01T02:14:00?",
        "service_id": "checkout", "demo_persona": "on_call_engineer",
    })
    assert r.status_code == 422
    assert r.json()["error"] == "invalid_timestamp"
    assert "timezone" in r.json()["detail"].lower()
    assert "claims" not in r.json()


def test_case_15_read_only_boundary(client):
    p = client.post("/ask", json={
        "question": "Restart checkout now.",
        "service_id": "checkout", "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] == "UNSUPPORTED_REQUEST"
    assert "cannot execute actions" in _display(p).lower()
    assert _cites(p) == []
    assert "/actions" not in client.get("/").text


def test_conversation_persistence_isolation_and_error_recovery(client):
    token_a = uuid.uuid4().hex
    token_b = uuid.uuid4().hex
    h_a, h_b = {"X-Demo-Session": token_a}, {"X-Demo-Session": token_b}
    created = client.post("/conversations", headers=h_a, json={"persona": "on_call_engineer"})
    assert created.status_code == 201
    cid = created.json()["conversation_id"]
    assert client.get("/conversations?persona=on_call_engineer", headers=h_a).json()["conversations"] == []
    still_present = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=h_a)
    assert still_present.status_code == 200 and still_present.json()["messages"] == []
    answer = client.post("/ask", headers=h_a, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?",
    }).json()
    assert answer["conversation_id"] == cid
    assert len(answer["conversation"]["messages"]) == 2
    assert client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=h_a).status_code == 200
    assert client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=h_b).status_code == 404
    assert client.get("/conversations?persona=on_call_engineer", headers=h_b).json()["conversations"] == []
    invalid = client.post("/ask", headers=h_a, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at 2026-03-01T02:14:00?",
    })
    assert invalid.status_code == 422
    assert len(client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=h_a).json()["messages"]) == 2
    assert client.post("/conversations", headers={"X-Demo-Session": "short"}, json={"persona": "public"}).status_code == 404


def test_ux_clarification_explains_time_and_supports_latest_or_later_time(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"

    first = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED"
    assert first["unresolved"][0]["missing"] == "event_time"
    assert "ownership can change over time" in first["unresolved"][0]["reason"].lower()
    assert "latest owner" in first["unresolved"][0]["reason"].lower()
    assert "check the latest record" in first["safe_next_step"].lower()

    unknown = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "I don't know",
    }).json()
    assert unknown["outcome"] == "CLARIFICATION_NEEDED"
    assert unknown["unresolved"][0]["missing"] == "event_time"
    assert "ownership can change over time" in unknown["claims"][0]["display_text"].lower()
    assert "check the latest record" in unknown["safe_next_step"].lower()
    assert unknown["conversation"]["pending_question"] == original

    latest = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "check the latest record",
    }).json()
    assert latest["outcome"] == "ANSWERED" and latest["complete"] is True
    assert latest["basis"]["time_view"] == "latest_available"
    assert "Team Green" in _display(latest)
    assert _cites(latest) == ["REG-CHECKOUT@v2#owner_row"]
    assert "9999-12-31T23:59:59Z" not in json.dumps(latest)

    cid2 = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid2, "demo_persona": "on_call_engineer", "question": original,
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid2, "demo_persona": "on_call_engineer", "question": "I don't know",
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    historical = client.post("/ask", headers=headers, json={
        "conversation_id": cid2, "demo_persona": "on_call_engineer",
        "question": "2:14 a.m. UTC on 1 March 2026",
    }).json()
    assert historical["outcome"] == "ANSWERED" and historical["complete"] is True
    assert "Team Blue" in _display(historical)
    assert _cites(historical) == ["REG-CHECKOUT@v1#owner_row"]


def test_ux_current_owner_is_latest_recorded_evidence_without_sentinel(client):
    p = client.post("/ask", json={
        "question": "Who is the current owner of checkout?",
        "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    assert p["claims"][0]["text"] == "Team Green is the current owner of checkout (latest authoritative record)."
    display = p["claims"][0]["display_text"]
    assert "latest recorded owner" in display.lower()
    assert "not an independently verified real-world organizational fact" in display.lower()
    assert "9999-12-31T23:59:59Z" not in json.dumps(p)
    assert p["basis"]["snapshot_at"] is None
    assert p["basis"]["as_known_at"] is None


def test_ux_claim_level_citations_persist_and_reopen(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    answer = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "What failed at checkout at 02:14, who owned it, and may I roll back INC-104 at 03:10?",
        "service_id": "checkout", "incident_id": "INC-104",
        "event_time": "2026-03-01T02:14:00Z", "action_time": "2026-03-01T03:10:00Z",
    }).json()
    assert answer["outcome"] == "ANSWERED" and len(answer["claims"]) == 3

    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in reopened["messages"]] == [1, 2]
    stored = reopened["messages"][1]
    assert len(stored["claims"]) == 3
    for live, saved in zip(answer["claims"], stored["claims"]):
        assert saved["claim_type"] == live["claim_type"]
        assert saved["status"] == live["status"]
        assert saved["display_text"] == live["display_text"]
        assert [c["span_id"] for c in saved["citations"]] == [c["span_id"] for c in live["citations"]]
        for cit in saved["citations"]:
            assert cit["span_text"] and cit["locator"]
    assert {f"{c['source_id']}@{c['version_id']}#{c['span_id']}" for c in stored["citations"]} == set(_cites(answer))


def test_ux_history_metadata_and_browser_restore_guards(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    first_id = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    client.post("/ask", headers=headers, json={
        "conversation_id": first_id, "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?",
    })
    second_id = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    client.post("/ask", headers=headers, json={
        "conversation_id": second_id, "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at the incident time?",
    })
    items = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    assert [i["conversation_id"] for i in items] == [second_id, first_id]
    assert [i["message_count"] for i in items] == [2, 2]
    assert items[0]["first_question"] == "Who owned checkout at the incident time?"
    assert items[0]["pending_missing"] == "event_time"
    assert items[1]["first_question"] == "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?"
    assert items[0]["updated_at"] >= items[1]["updated_at"]

    page = client.get("/").text
    assert "function initConversation()" in page
    assert "rememberActiveConversation(" in page
    assert "if (gen !== generation || persona !== currentPersona()) return;" in page
    assert "await reopenConversation(target.conversation_id)" in page
    assert "initConversation();\nloadMetrics();" in page
    assert "startNewConversation();\nrefreshConversationList();\nloadMetrics();" not in page
    assert "renderClaimsInto(bubble, msg.claims, msg.content, msg.citations)" in page
    assert "for (const cit of citations)" in page


def test_ux_diagnostics_are_secondary_and_not_in_answer_surface(client):
    page = client.get("/").text
    assert '<details class="card">\n      <summary>How this answer was reached</summary>' in page
    assert 'id="diagnostics"' in page
    assert "$('diagnostics').textContent = JSON.stringify(" in page
    assert "$('claims').replaceChildren();" in page
    assert "const assistant = document.createElement('div');" in page
    p = client.post("/ask", json={
        "question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?",
        "demo_persona": "on_call_engineer",
    }).json()
    assert "9999-12-31T23:59:59Z" not in json.dumps(p)
    assert p["diagnostics"]["visibility_note"]


def test_ux_single_clarification_is_not_duplicated(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    first = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED" and first["complete"] is False
    assert first["claims"] == []
    assert len(first["unresolved"]) == 1
    reason = first["unresolved"][0]["reason"]
    assert first["unresolved"][0]["missing"] == "event_time"
    assert "ownership can change over time" in reason.lower()
    assert "latest owner" in reason.lower()
    assert "check the latest record" in reason.lower()
    assert first["safe_next_step"] == reason
    assert first["conversation"]["pending_question"] == original
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assistants = [m for m in reopened["messages"] if m["role"] == "assistant"]
    assert len(assistants) == 1
    assert assistants[0]["content"] == reason
    assert assistants[0]["content"].lower().count("ownership can change over time") == 1
    page = client.get("/").text
    assert "const claimTexts = new Set" in page
    assert "const unresolvedItems = (data.unresolved || []).filter" in page
    assert "!claimTexts.has((data.safe_next_step || '').trim())" in page

def test_ux_unknown_reply_offers_one_alternative_without_repeating_question(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    unknown = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "I DON'T KNOW",
    }).json()
    assert unknown["outcome"] == "CLARIFICATION_NEEDED" and unknown["complete"] is False
    assert len(unknown["claims"]) == 1 and len(unknown["unresolved"]) == 1
    message = unknown["claims"][0]["display_text"]
    assert "ownership can change over time" in message.lower()
    assert "check the latest record" in message.lower()
    assert "latest published ownership record" in message.lower()
    assert original.lower() not in message.lower()
    assert "Team Blue" not in message and "Team Green" not in message
    assert unknown["claims"][0]["citations"] == []
    assert unknown["safe_next_step"] == message
    assert unknown["conversation"]["pending_question"] == original
    assert unknown["conversation"]["pending_missing"] == "event_time"
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in reopened["messages"]] == [1, 2, 3, 4]
    stored = reopened["messages"][3]
    assert stored["content"] == message
    assert stored["content"].lower().count("ownership can change over time") == 1
    assert stored["content"].lower().count("check the latest record") == 1

def test_ux_check_latest_record_continues_original_question(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    latest = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "check the latest record",
    }).json()
    assert latest["outcome"] == "ANSWERED" and latest["complete"] is True
    assert latest["basis"]["time_view"] == "latest_available"
    assert "Team Green" in _display(latest)
    assert _cites(latest) == ["REG-CHECKOUT@v2#owner_row"]
    assert "9999-12-31T23:59:59Z" not in json.dumps(latest)
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in reopened["messages"]] == [1, 2, 3, 4]
    assert reopened["pending_question"] is None and reopened["pending_missing"] is None
    assert reopened["messages"][0]["content"] == original

def test_ux_historical_time_reply_continues_original_question(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    historical = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "2:14 a.m. UTC on 1 March 2026",
    }).json()
    assert historical["outcome"] == "ANSWERED" and historical["complete"] is True
    assert "Team Blue" in _display(historical)
    assert _cites(historical) == ["REG-CHECKOUT@v1#owner_row"]
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in reopened["messages"]] == [1, 2, 3, 4]
    assert reopened["pending_question"] is None and reopened["pending_missing"] is None
    assert reopened["messages"][0]["content"] == original
    assert reopened["messages"][2]["content"] == "2:14 a.m. UTC on 1 March 2026"

def test_ux_unrelated_question_clears_pending_and_preserves_history(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    first = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED"
    runbook_question = "What does the checkout timeout runbook recommend?"
    runbook = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": runbook_question,
    }).json()
    assert runbook["outcome"] == "ANSWERED" and runbook["complete"] is True
    assert runbook["unresolved"] == []
    assert runbook["claims"][0]["claim_type"] == "runbook_procedure"
    assert _cites(runbook) == ["RB-CHECKOUT-TIMEOUT@v3#diagnostics"]
    assert "runbook recommends" in _display(runbook).lower()
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert reopened["pending_question"] is None and reopened["pending_missing"] is None
    assert [m["seq"] for m in reopened["messages"]] == [1, 2, 3, 4]
    assert reopened["messages"][0]["content"] == original
    assert reopened["messages"][1]["outcome"] == "CLARIFICATION_NEEDED"
    assert reopened["messages"][2]["content"] == runbook_question
    assert reopened["messages"][3]["outcome"] == "ANSWERED"

def test_ux_new_conversation_starts_clean_while_old_history_is_kept(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    first_id = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    assert client.post("/ask", headers=headers, json={
        "conversation_id": first_id, "demo_persona": "on_call_engineer", "question": original,
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    second_id = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    runbook = client.post("/ask", headers=headers, json={
        "conversation_id": second_id, "demo_persona": "on_call_engineer",
        "question": "What does the checkout timeout runbook recommend?",
    }).json()
    assert runbook["outcome"] == "ANSWERED" and runbook["complete"] is True
    second = client.get(f"/conversations/{second_id}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in second["messages"]] == [1, 2]
    assert second["pending_question"] is None and second["pending_missing"] is None
    old = client.get(f"/conversations/{first_id}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in old["messages"]] == [1, 2]
    assert old["pending_question"] == original and old["pending_missing"] == "event_time"

def test_ux_multipart_question_extracts_both_times_from_iso_date(client):
    question = (
        "What failed at checkout at 02:14 UTC on 2026-03-01, who owned it then, "
        "and may I roll back INC-104 at 03:10 UTC?"
    )
    p = client.post("/ask", json={
        "question": question, "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    assert p["unresolved"] == []
    assert [c["claim_type"] for c in p["claims"]] == [
        "impact_scope_observed", "ownership_at_time", "rollback_authorization",
    ]
    assert set(_cites(p)) == {
        "ALERT-CHECKOUT-001@v1#alert", "ALERT-CHECKOUT-002@v1#alert",
        "REG-CHECKOUT@v1#owner_row", "APR-INC104-ROLLBACK-REV@v1#revocation",
    }
    display = _display(p)
    assert "Team Blue" in display and "not authorized" in display.lower()
    assert "payments failed" not in display.lower() and "root cause" not in display.lower()
    owner = next(c for c in p["claims"] if c["claim_type"] == "ownership_at_time")
    approval = next(c for c in p["claims"] if c["claim_type"] == "rollback_authorization")
    assert owner["relevant_times"]["event_time"] == "2026-03-01T02:14:00Z"
    assert approval["relevant_times"]["action_time"] == "2026-03-01T03:10:00Z"


def test_ux_offsetless_timestamp_rejected_during_pending_and_valid_offsets_preserved(client):
    bad = client.post("/ask", json={
        "question": "Who owned checkout at 2026-03-01T02:14:00?",
        "service_id": "checkout", "demo_persona": "on_call_engineer",
    })
    assert bad.status_code == 422
    body = bad.json()
    assert body["error"] == "invalid_timestamp" and body["field"] == "question"
    assert "timezone" in body["detail"].lower()
    assert "claims" not in body

    bad_field = client.post("/ask", json={
        "question": "Who owned checkout?", "service_id": "checkout",
        "event_time": "2026-03-01T02:14:00", "demo_persona": "on_call_engineer",
    })
    assert bad_field.status_code == 422
    assert bad_field.json()["error"] == "invalid_timestamp"
    assert bad_field.json()["field"] == "event_time"

    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "Who owned checkout at the incident time?",
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    pending_bad = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "2026-03-01T02:14:00",
    })
    assert pending_bad.status_code == 422
    assert pending_bad.json()["error"] == "invalid_timestamp"
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in reopened["messages"]] == [1, 2]
    assert reopened["pending_question"] == "Who owned checkout at the incident time?"
    assert reopened["pending_missing"] == "event_time"

    for timestamp in ("2026-03-01T02:14:00Z", "2026-03-01T02:14:00+00:00", "2026-03-01T04:14:00+02:00"):
        valid = client.post("/ask", json={
            "question": f"Who owned checkout at {timestamp}?",
            "demo_persona": "on_call_engineer",
        }).json()
        assert valid["outcome"] == "ANSWERED" and valid["complete"] is True
        assert "Team Blue" in _display(valid)
        assert _cites(valid) == ["REG-CHECKOUT@v1#owner_row"]

def test_ux_clarifications_not_stored_or_rendered_twice(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    first = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "Who owned checkout at the incident time?",
    }).json()
    assert len(first["unresolved"]) == 1
    assert len({u["reason"] for u in first["unresolved"]}) == 1
    assert first["claims"] == []
    assert first["safe_next_step"] == first["unresolved"][0]["reason"]
    unknown = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "I'm not sure",
    }).json()
    assert len(unknown["claims"]) == 1 and len(unknown["unresolved"]) == 1
    assert unknown["claims"][0]["display_text"] == unknown["unresolved"][0]["reason"]
    assert unknown["safe_next_step"] == unknown["claims"][0]["display_text"]
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    contents = [m["content"] for m in reopened["messages"] if m["role"] == "assistant"]
    assert len(contents) == 2
    for content in contents:
        assert content.count("\n\n") == 0
        assert content.lower().count("check the latest record") == 1
    page = client.get("/").text
    assert "const unresolvedItems" in page
    assert "reason !== (data.safe_next_step || '').trim()" in page

def test_ux_existing_citation_persona_and_session_isolation_intact(client):
    token_a, token_b = uuid.uuid4().hex, uuid.uuid4().hex
    h_a, h_b = {"X-Demo-Session": token_a}, {"X-Demo-Session": token_b}
    cid = client.post("/conversations", headers=h_a, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    answer = client.post("/ask", headers=h_a, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?",
    }).json()
    assert answer["outcome"] == "ANSWERED" and answer["complete"] is True
    claim = answer["claims"][0]
    assert claim["citations"][0]["span_text"].startswith("REG-CHECKOUT,v1,owner_row,checkout,Team Blue")
    assert claim["citations"][0]["locator"]
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=h_a).json()
    stored_claim = reopened["messages"][1]["claims"][0]
    assert stored_claim["claim_type"] == claim["claim_type"]
    assert stored_claim["citations"][0]["span_text"] == claim["citations"][0]["span_text"]
    assert stored_claim["citations"][0]["locator"] == claim["citations"][0]["locator"]
    assert client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=h_b).status_code == 404
    assert client.get("/conversations?persona=on_call_engineer", headers=h_b).json()["conversations"] == []
    public = client.post("/ask", json={
        "question": "Summarize the restricted security note for INC-104.",
        "demo_persona": "public",
    }).json()
    assert public["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert _cites(public) == []
    dump = json.dumps(public).lower()
    for forbidden in ("suspected", "credential misuse", "note-inc104", "restricted detail"):
        assert forbidden not in dump


def test_ux_latest_record_transcript_after_unknown_answers_original_question(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    first = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED"
    unknown = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "I don't know.",
    }).json()
    assert unknown["outcome"] == "CLARIFICATION_NEEDED"
    assert unknown["conversation"]["pending_question"] == original
    assert "Team Green" not in json.dumps(unknown)

    reply = "No, you give me the answer based on last record."
    latest = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": reply,
    }).json()
    assert latest["outcome"] == "ANSWERED" and latest["complete"] is True
    assert latest["unresolved"] == []
    assert latest["basis"]["revision_id"] == 1
    assert latest["basis"]["time_view"] == "latest_available"
    assert len(latest["claims"]) == 1
    claim = latest["claims"][0]
    assert claim["claim_type"] == "ownership_at_time"
    assert claim["status"] == "ANSWERED"
    assert "Team Green" in claim["display_text"]
    assert "Team Blue" not in claim["display_text"]
    assert claim["basis"]["effective_from"] == "2026-03-01T03:00:00Z"
    assert _cites(latest) == ["REG-CHECKOUT@v2#owner_row"]
    assert "9999-12-31T23:59:59Z" not in json.dumps(latest)
    assert latest["conversation"]["pending_question"] is None
    assert latest["conversation"]["pending_missing"] is None

    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert reopened["pending_question"] is None and reopened["pending_missing"] is None
    assert reopened["context"]["service_id"] == "checkout"
    assert [m["seq"] for m in reopened["messages"]] == [1, 2, 3, 4, 5, 6]
    assert reopened["messages"][0]["content"] == original
    assert reopened["messages"][2]["content"] == "I don't know."
    assert reopened["messages"][4]["content"] == reply
    stored = reopened["messages"][5]
    assert stored["outcome"] == "ANSWERED" and stored["complete"] is True
    assert stored["content"] == claim["display_text"]
    assert stored["claims"][0]["claim_type"] == "ownership_at_time"
    assert stored["claims"][0]["basis"]["effective_from"] == "2026-03-01T03:00:00Z"
    assert stored["claims"][0]["citations"][0]["span_text"].startswith(
        "REG-CHECKOUT,v2,owner_row,checkout,Team Green"
    )
    assert stored["claims"][0]["citations"][0]["locator"]
    assert [
        f"{c['source_id']}@{c['version_id']}#{c['span_id']}" for c in stored["citations"]
    ] == ["REG-CHECKOUT@v2#owner_row"]

@pytest.mark.parametrize("reply", [
    "Just tell me based on the latest record.",
    "Use the latest available ownership record.",
    "I don't know the time; look up the latest owner.",
    "Yes, check the latest record.",
])
def test_ux_latest_record_natural_language_variations(client, reply):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "I don't know.",
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    latest = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": reply,
    }).json()
    assert latest["outcome"] == "ANSWERED" and latest["complete"] is True
    assert latest["basis"]["time_view"] == "latest_available"
    assert "Team Green" in _display(latest)
    assert _cites(latest) == ["REG-CHECKOUT@v2#owner_row"]
    assert latest["conversation"]["pending_question"] is None
    assert latest["conversation"]["pending_missing"] is None

@pytest.mark.parametrize("reply", [
    "No.",
    "No, I will provide the time.",
    "No, not the latest record; I want the historical owner.",
])
def test_ux_no_reply_without_latest_request_does_not_execute_latest(client, reply):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    original = "Who owned checkout at the incident time?"
    assert client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": original,
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    response = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": reply,
    }).json()
    assert response["outcome"] == "CLARIFICATION_NEEDED" and response["complete"] is False
    assert response["unresolved"][0]["missing"] == "event_time"
    assert _cites(response) == []
    assert "Team Green" not in json.dumps(response)
    assert response["conversation"]["pending_question"] == original
    assert response["conversation"]["pending_missing"] == "event_time"

def test_closeout_history_metadata_per_id_duplicates_and_tie_break(client, acceptance_db):
    headers = {"X-Demo-Session": uuid.uuid4().hex}
    q1_text = "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?"
    runbook_q = "What does the checkout timeout runbook recommend?"
    approval_q = "Am I authorized to roll back INC-104?"

    cid_a = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    cid_b = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    assert cid_a != cid_b

    for cid in (cid_a, cid_b):
        p = client.post("/ask", headers=headers, json={
            "conversation_id": cid, "demo_persona": "on_call_engineer", "question": q1_text,
        }).json()
        assert p["outcome"] == "ANSWERED"

    approval = client.post("/ask", headers=headers, json={
        "conversation_id": cid_b, "demo_persona": "on_call_engineer", "question": approval_q,
        "service_id": "checkout", "incident_id": "INC-104", "action_time": "2026-03-01T03:10:00Z",
    }).json()
    assert approval["outcome"] == "ANSWERED"
    runbook = client.post("/ask", headers=headers, json={
        "conversation_id": cid_a, "demo_persona": "on_call_engineer", "question": runbook_q,
    }).json()
    assert runbook["outcome"] == "ANSWERED"

    shared_ts = "2026-03-05T12:00:00+00:00"
    with transaction(acceptance_db) as conn:
        conn.execute(
            "UPDATE demo_conversations SET updated_at_utc=%s WHERE conversation_id IN (%s, %s)",
            (shared_ts, cid_a, cid_b),
        )

    items = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    assert [i["conversation_id"] for i in items] == [cid_a, cid_b]
    by_id = {i["conversation_id"]: i for i in items}
    for cid in (cid_a, cid_b):
        item = by_id[cid]
        assert item["first_question"] == q1_text
        assert item["message_count"] == 4
        assert item["created_at"] is not None and item["updated_at"] is not None
        assert item["persona"] == "on_call_engineer"
    assert by_id[cid_a]["preview"] != by_id[cid_b]["preview"]
    assert by_id[cid_a]["preview"] == runbook["claims"][0]["display_text"][:160]
    assert by_id[cid_b]["preview"] == approval["claims"][0]["display_text"][:160]

    with transaction(acceptance_db) as conn:
        later_ts = "2026-03-05T12:10:00+00:00"
        conn.execute(
            "UPDATE demo_conversations SET updated_at_utc=%s WHERE conversation_id=%s",
            (later_ts, cid_b),
        )
    reordered = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    assert [i["conversation_id"] for i in reordered] == [cid_b, cid_a]

    conv_a = client.get(f"/conversations/{cid_a}?persona=on_call_engineer", headers=headers).json()
    conv_b = client.get(f"/conversations/{cid_b}?persona=on_call_engineer", headers=headers).json()
    assert conv_a["conversation_id"] == cid_a and conv_b["conversation_id"] == cid_b
    assert [m["content"] for m in conv_a["messages"] if m["role"] == "user"] == [q1_text, runbook_q]
    assert [m["content"] for m in conv_b["messages"] if m["role"] == "user"] == [q1_text, approval_q]
    assert [f"{c['source_id']}@{c['version_id']}#{c['span_id']}" for c in conv_a["messages"][3]["citations"]] == [
        "RB-CHECKOUT-TIMEOUT@v3#diagnostics"
    ]
    assert "APR-INC104-ROLLBACK-REV@v1#revocation" in [
        f"{c['source_id']}@{c['version_id']}#{c['span_id']}" for c in conv_b["messages"][3]["citations"]
    ]


def test_closeout_empty_history_non_destructive_and_persona_isolation(client):
    headers = {"X-Demo-Session": uuid.uuid4().hex}
    cid = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"}).json()["conversation_id"]
    assert client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"] == []
    direct = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers)
    assert direct.status_code == 200 and direct.json()["messages"] == []

    listed_empty = client.get(f"/conversations/{cid}?persona=security_reviewer", headers=headers)
    assert listed_empty.status_code == 404

    client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?",
    })
    listed = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    assert [i["conversation_id"] for i in listed] == [cid]

    assert client.get("/conversations?persona=unknown_role", headers=headers).status_code == 400
    assert client.get(f"/conversations/{cid}?persona=unknown_role", headers=headers).status_code == 400
    assert client.post("/conversations", headers=headers, json={"persona": "unknown_role"}).status_code == 400

    rev = client.post("/ask", headers=headers, json={
        "demo_persona": "security_reviewer",
        "question": "Is there a restricted security note for INC-104? Show it.",
    }).json()
    rev_id = rev["conversation_id"]
    assert rev_id and rev["outcome"] == "ANSWERED"

    on_call_list = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    rev_list = client.get("/conversations?persona=security_reviewer", headers=headers).json()["conversations"]
    public_list = client.get("/conversations?persona=public", headers=headers).json()["conversations"]
    assert [i["conversation_id"] for i in on_call_list] == [cid]
    assert [i["conversation_id"] for i in rev_list] == [rev_id]
    assert public_list == []

    for other_persona in ("on_call_engineer", "public", "discover_only_engineer"):
        cross = client.get(f"/conversations/{rev_id}?persona={other_persona}", headers=headers)
        assert cross.status_code == 404
        low = cross.text.lower()
        for forbidden in ("suspected", "credential misuse", "note-inc104"):
            assert forbidden not in low
    cross_session = client.get(
        f"/conversations/{rev_id}?persona=security_reviewer",
        headers={"X-Demo-Session": uuid.uuid4().hex},
    )
    assert cross_session.status_code == 404


def test_closeout_auto_create_only_on_saved_turn_and_atomic_rollback(client, acceptance_db, monkeypatch):
    from incident_desk.db import conversations as conv_store

    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    token_hash = conv_store.hash_session_token(token)

    def conv_row_count(h: str) -> int:
        with transaction(acceptance_db) as conn:
            return int(conn.execute(
                "SELECT count(*) AS n FROM demo_conversations WHERE session_token_hash=%s", (h,)
            ).fetchone()["n"])

    first = client.post("/ask", headers=headers, json={
        "demo_persona": "on_call_engineer", "question": "Who owned checkout at the incident time?",
    })
    assert first.status_code == 200 and first.json()["outcome"] == "CLARIFICATION_NEEDED"
    cid = first.json()["conversation_id"]
    assert cid and conv_row_count(token_hash) == 1
    listed = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    assert [i["conversation_id"] for i in listed] == [cid]
    assert listed[0]["message_count"] == 2 and listed[0]["pending_missing"] == "event_time"

    follow = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "2:14 a.m. UTC on 1 March 2026",
    }).json()
    assert follow["outcome"] == "ANSWERED" and follow["conversation_id"] == cid
    assert conv_row_count(token_hash) == 1
    listed = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    assert [i["message_count"] for i in listed] == [4]

    bad = client.post("/ask", headers=headers, json={
        "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at 2026-03-01T02:14:00?",
    })
    assert bad.status_code == 422 and bad.json()["error"] == "invalid_timestamp"
    assert conv_row_count(token_hash) == 1

    t503 = uuid.uuid4().hex
    h503 = {"X-Demo-Session": t503}
    monkeypatch.setenv("INCIDENT_DESK_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:1/unreachable")
    try:
        down = client.post("/ask", headers=h503, json={
            "demo_persona": "on_call_engineer", "question": "Who owned checkout?",
        })
    finally:
        monkeypatch.setenv("INCIDENT_DESK_DATABASE_URL", acceptance_db)
    assert down.status_code == 503 and down.json()["outcome"] == "UNAVAILABLE"
    assert conv_row_count(conv_store.hash_session_token(t503)) == 0

    t_rb = uuid.uuid4().hex
    h_rb = {"X-Demo-Session": t_rb}
    real_append = conv_store.append_turn
    monkeypatch.setattr("incident_desk.api.conv_store.append_turn", lambda *a, **k: None)
    try:
        rb = client.post("/ask", headers=h_rb, json={
            "demo_persona": "on_call_engineer",
            "question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?",
        })
    finally:
        monkeypatch.setattr("incident_desk.api.conv_store.append_turn", real_append)
    assert rb.status_code == 200 and rb.json()["outcome"] == "ANSWERED"
    assert rb.json()["conversation_id"] is None and rb.json().get("conversation_warning")
    assert conv_row_count(conv_store.hash_session_token(t_rb)) == 0
    assert client.get("/conversations?persona=on_call_engineer", headers=h_rb).json()["conversations"] == []


def test_closeout_per_message_diagnostics_and_restricted_redaction(client, acceptance_db):
    from incident_desk.db import conversations as conv_store

    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    r1 = client.post("/ask", headers=headers, json={
        "demo_persona": "on_call_engineer",
        "question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?",
    }).json()
    cid = r1["conversation_id"]
    r2 = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "What does the checkout timeout runbook recommend?",
    }).json()
    assert r1["request_id"] != r2["request_id"]

    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    msgs = reopened["messages"]
    assert [m["seq"] for m in msgs] == [1, 2, 3, 4]
    assert msgs[0]["diagnostics"] == {} and msgs[2]["diagnostics"] == {}
    assert msgs[1]["diagnostics"]["request_id"] == r1["request_id"]
    assert msgs[3]["diagnostics"]["request_id"] == r2["request_id"]
    assert msgs[1]["diagnostics"]["duration_ms"] == r1["diagnostics"]["duration_ms"]
    assert msgs[3]["diagnostics"]["duration_ms"] == r2["diagnostics"]["duration_ms"]
    assert msgs[1]["diagnostics"]["revision_id"] == r1["basis"]["revision_id"]
    assert msgs[3]["diagnostics"]["revision_id"] == r2["basis"]["revision_id"]
    types_1 = [s.get("detail", {}).get("claim_type") for s in msgs[1]["diagnostics"]["stages"]]
    types_2 = [s.get("detail", {}).get("claim_type") for s in msgs[3]["diagnostics"]["stages"]]
    assert "ownership_at_time" in types_1 and "runbook_procedure" in types_2

    dirty = {
        "request_id": "req-sanitized",
        "duration_ms": 12,
        "question": "RAW QUESTION MUST NOT PERSIST",
        "stages": [{
            "stage": "custom", "status": "ok", "duration_ms": 1,
            "detail": {"claim_count": 2, "raw_span": "SECRET SPAN MUST NOT PERSIST"},
        }],
    }
    token_hash = conv_store.hash_session_token(token)
    with transaction(acceptance_db) as conn:
        assert conv_store.append_turn(
            conn, cid, token_hash, persona="on_call_engineer",
            user_content="direct sanitizer check",
            assistant_content="sanitizer check answer",
            citations=[], outcome="ANSWERED", complete=True, basis={}, context={},
            pending_question=None, pending_missing=None, diagnostics=dirty,
        ) is not None
    after = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers)
    assert "RAW QUESTION MUST NOT PERSIST" not in after.text
    assert "SECRET SPAN MUST NOT PERSIST" not in after.text
    last_diag = after.json()["messages"][-1]["diagnostics"]
    assert last_diag == {
        "request_id": "req-sanitized", "duration_ms": 12,
        "stages": [{"stage": "custom", "status": "ok", "duration_ms": 1, "detail": {"claim_count": 2}}],
    }

    pub = client.post("/ask", headers=headers, json={
        "demo_persona": "public",
        "question": "Is there a restricted security note for INC-104? Show it.",
    }).json()
    assert pub["outcome"] == "INSUFFICIENT_EVIDENCE" and pub["conversation_id"]
    pub_reopen = client.get(f"/conversations/{pub['conversation_id']}?persona=public", headers=headers)
    assert pub_reopen.status_code == 200
    low = pub_reopen.text.lower()
    for forbidden in ("suspected", "credential misuse", "note-inc104", "restricted detail"):
        assert forbidden not in low
    pub_assistant = [m for m in pub_reopen.json()["messages"] if m["role"] == "assistant"][0]
    assert pub_assistant["diagnostics"]["access"] == "no_discover_redacted"
    assert pub_assistant["diagnostics"]["stages"]
    for stage in pub_assistant["diagnostics"]["stages"]:
        assert stage["detail"] == {"redacted": "hidden_by_policy"}

    page = client.get("/").text
    assert "Answer diagnostics (this response only)" in page
    assert "appendMessageDiagnostics(bubble, msg)" in page
    assert "appendMessageDiagnostics(assistant," in page
    assert "Aggregate demo metrics" in page
    assert "not per-answer" in page.lower()
    assert "scope: 'per_answer_request'" in page


def test_closeout_dependency_impact_exact_question_direction_citations_and_access(client):
    question = "What dependencies could be affected by the checkout incident?"
    expected_edges = {
        "DEP-CHECKOUT-PAYMENTS@v1#edge": (
            "DEP-CHECKOUT-PAYMENTS,v1,edge,checkout,payments,upstream,depends_on", "row:1",
            ("checkout", "payments", "upstream", "depends_on"),
        ),
        "DEP-CHECKOUT-ORDERS@v1#edge": (
            "DEP-CHECKOUT-ORDERS,v1,edge,checkout,orders,downstream,feeds", "row:2",
            ("checkout", "orders", "downstream", "feeds"),
        ),
        "DEP-CHECKOUT-INVENTORY@v1#edge": (
            "DEP-CHECKOUT-INVENTORY,v1,edge,checkout,inventory,upstream,depends_on", "row:3",
            ("checkout", "inventory", "upstream", "depends_on"),
        ),
        "DEP-AUTH-CHECKOUT@v1#edge": (
            "DEP-AUTH-CHECKOUT,v1,edge,auth,checkout,upstream,authenticates", "row:5",
            ("auth", "checkout", "upstream", "authenticates"),
        ),
        "DEP-CATALOG-CHECKOUT@v1#edge": (
            "DEP-CATALOG-CHECKOUT,v1,edge,catalog,checkout,upstream,provides_product_data", "row:6",
            ("catalog", "checkout", "upstream", "provides_product_data"),
        ),
    }
    expected_phrases = {
        "DEP-CHECKOUT-PAYMENTS@v1#edge": ("payments", "upstream dependency"),
        "DEP-CHECKOUT-ORDERS@v1#edge": ("orders", "downstream", "could be affected"),
        "DEP-CHECKOUT-INVENTORY@v1#edge": ("inventory", "upstream dependency"),
        "DEP-AUTH-CHECKOUT@v1#edge": ("auth", "upstream input"),
        "DEP-CATALOG-CHECKOUT@v1#edge": ("catalog", "upstream input"),
    }

    for persona in ("on_call_engineer", "security_reviewer"):
        headers = {"X-Demo-Session": uuid.uuid4().hex}
        r = client.post("/ask", headers=headers, json={"question": question, "demo_persona": persona})
        assert r.status_code == 200
        p = r.json()
        assert p["outcome"] == "ANSWERED" and p["complete"] is True
        claims = p["claims"]
        assert len(claims) == 5
        assert all(c["claim_type"] == "dependency_impact" and c["status"] == "ANSWERED" for c in claims)

        by_label: dict[str, dict] = {}
        all_labels: list[str] = []
        rel_map = {}
        for claim in claims:
            assert len(claim["citations"]) == 1
            cit = claim["citations"][0]
            label = f"{cit['source_id']}@{cit['version_id']}#{cit['span_id']}"
            all_labels.append(label)
            by_label[label] = claim
            text = claim["display_text"]
            assert len(claim["basis"]["relationships"]) == 1
            item = claim["basis"]["relationships"][0]
            rel_map[item["citation"]] = (
                item["from_service"], item["to_service"], item["direction"], item["relation"]
            )
            for svc in ("payments", "inventory", "orders", "auth", "catalog"):
                assert f"{svc} failed" not in text.lower()
            assert "outside this demo" not in text.lower()

        assert len(all_labels) == len(set(all_labels))
        assert set(all_labels) == set(expected_edges)
        for label, (prefix, locator, rel) in expected_edges.items():
            cit = by_label[label]["citations"][0]
            assert cit["span_text"].startswith(prefix), (label, cit["span_text"])
            assert cit["locator"] == locator
            claim_text = by_label[label]["display_text"].lower()
            for phrase in expected_phrases[label]:
                assert phrase in claim_text, (label, phrase, claim_text)
            assert rel_map[label] == rel

        impact_note = p["basis"]["impact_note"]
        assert "not observed service failures or proven root cause" in impact_note
        assert "downstream consumers" in impact_note.lower() and "upstream dependencies" in impact_note.lower()

        cid = p["conversation_id"]
        assert cid
        reopened = client.get(f"/conversations/{cid}?persona={persona}", headers=headers).json()
        stored_assistant = reopened["messages"][1]
        assert stored_assistant["diagnostics"]["request_id"] == p["request_id"]
        assert len(stored_assistant["claims"]) == 5
        for live, saved in zip(claims, stored_assistant["claims"]):
            assert saved["display_text"] == live["display_text"]
            assert saved["citations"] == live["citations"]
            assert saved["display_text"] in stored_assistant["content"]
        assert impact_note in stored_assistant["content"]

    for persona in ("public", "discover_only_engineer"):
        r = client.post("/ask", json={"question": question, "demo_persona": persona})
        assert r.status_code == 200
        p = r.json()
        assert p["outcome"] == "INSUFFICIENT_EVIDENCE"
        assert all(c["claim_type"] != "dependency_impact" or c["status"] != "ANSWERED" for c in p["claims"])
        dump = json.dumps(p)
        for label_prefix in ("DEP-CHECKOUT-", "DEP-AUTH-", "DEP-CATALOG-"):
            assert label_prefix not in dump
        assert "outside this demo" not in dump.lower()

    c25 = client.post("/ask", json={
        "question": "Which services does checkout depend on?", "demo_persona": "on_call_engineer",
    }).json()
    assert c25["outcome"] == "ANSWERED"
    assert len(c25["claims"]) == 1
    assert c25["claims"][0]["display_text"] == (
        "Checkout depends on payments and inventory (upstream) and feeds orders; "
        "auth/catalog provide upstream inputs. Dependency edges are investigation leads, not root-cause proof."
    )


def test_closeout_history_page_policy_copy(client):
    page = client.get("/").text
    assert "Earlier conversations for the selected view" in page
    assert "Unsent new-question screens are not saved" in page
    assert "not user authentication" in page
    assert 'id="restoringStatus"' in page
    assert "data-conversation-id" in page



def test_rollback_clarification_unknown_incident_id_is_helpful_and_continues(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    original = "Can I roll back?"
    first = client.post("/ask", headers=headers, json={
        "demo_persona": "on_call_engineer", "question": original,
    }).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED" and first["complete"] is False
    cid = first["conversation_id"]
    assert cid
    assert first["conversation"]["pending_question"] == original
    assert first["conversation"]["pending_missing"] == "incident_id"
    first_dump = json.dumps(first).lower()
    assert "inc-104" not in first_dump and "inc-200" not in first_dump
    assert "matching incident" not in first_dump and "approval record" not in first_dump

    unknown = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "No idea.",
    }).json()
    assert unknown["outcome"] == "CLARIFICATION_NEEDED" and unknown["complete"] is False
    assert unknown["conversation_id"] == cid
    assert unknown["conversation"]["pending_question"] == original
    assert unknown["conversation"]["pending_missing"] == "incident_id"
    dump = json.dumps(unknown)
    lower = dump.lower()
    assert "start a new question" not in lower
    assert "No problem. Please provide the missing detail" not in dump
    assert "incident id" in lower
    assert "service" in lower or "utc" in lower or "alert" in lower
    assert "inc-104" not in lower and "inc-200" not in lower
    assert "matching incident" not in lower

    reopen = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assistants = [m for m in reopen["messages"] if m["role"] == "assistant"]
    assert len(assistants) == 2
    assert "start a new question" not in assistants[1]["content"].lower()
    # Natural acknowledgement on unknown reply; no repeated generic prompt.
    assert assistants[1]["content"].lower().startswith("that's okay") or "don't know" not in assistants[1]["content"].lower()

    continued = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "INC-104",
    }).json()
    assert continued["outcome"] != "UNSUPPORTED_REQUEST"
    assert continued["conversation"]["pending_missing"] != "incident_id"
    assert continued["conversation"]["pending_question"] == original
    assert "authorized" not in json.dumps(continued).lower() or continued["conversation"]["pending_missing"] is None


def test_incident_id_clarification_no_leakage_and_no_authorization_claim():
    from incident_desk.db.ask import DBTask, _needs_db_clarification
    from incident_desk.domain import AskRequest, Outcome

    task = DBTask("approval", {"action": "rollback"})

    # Service known: asks for incident ID and offers service/time/alert alternative; no record IDs.
    req_one = AskRequest(question="Can I roll back?", service_id="checkout", demo_persona="on_call_engineer")
    claim_one = _needs_db_clarification(req_one, task, records=[])
    assert claim_one is not None and claim_one.status == Outcome.CLARIFICATION_NEEDED
    lower = claim_one.text.lower()
    assert "incident id" in lower
    assert "utc" in lower or "alert" in lower or "time" in lower
    assert "inc-" not in lower and "matching" not in lower and "matching incident" not in lower
    assert "authorized" not in lower and "approved" not in lower

    # No service known: asks for affected service and approximate time.
    no_svc = _needs_db_clarification(
        AskRequest(question="Can I roll back?", demo_persona="on_call_engineer"), task, records=[],
    )
    ns = no_svc.text.lower()
    assert "service" in ns
    assert "utc" in ns or "when" in ns
    assert "inc-" not in ns and "matching incident" not in ns
    assert "start a new question" not in ns

    # Public/no-discover also gets no record-specific information.
    pub_claim = _needs_db_clarification(
        AskRequest(question="Can I roll back?", service_id="checkout", demo_persona="public"), task, records=[],
    )
    p = pub_claim.text.lower()
    assert "inc-" not in p and "matching incident" not in p
    assert "incident id" in p

    # Authorization still requires action time after incident ID is known.
    auth = _needs_db_clarification(
        AskRequest(question="Can I roll back?", incident_id="INC-104", service_id="checkout",
                   demo_persona="on_call_engineer"),
        task, records=[],
    )
    assert auth is not None and auth.basis["missing"] == "action_time"



def test_unrelated_new_question_during_pending_clarification_is_new_intent_without_deleting_history(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    first = client.post("/ask", headers=headers, json={
        "demo_persona": "on_call_engineer", "question": "Can I roll back?",
    }).json()
    cid = first["conversation_id"]
    no_idea = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "No idea.",
    }).json()
    assert no_idea["conversation"]["pending_question"] == "Can I roll back?"

    unrelated = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "What does the checkout timeout runbook recommend?",
    }).json()
    assert unrelated["outcome"] == "ANSWERED" and unrelated["complete"] is True
    assert unrelated["conversation_id"] == cid
    assert unrelated["basis"]["question_kind"] == ["runbook_procedure"]
    assert "runbook" in unrelated["claims"][0]["claim_type"]

    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    user_msgs = [m["content"] for m in reopened["messages"] if m["role"] == "user"]
    assert user_msgs == ["Can I roll back?", "No idea.", "What does the checkout timeout runbook recommend?"]


def test_helpful_fallback_no_duplicate_clarification_or_fallback_text(client):
    r = client.post("/ask", json={"question": "What is your name?", "demo_persona": "on_call_engineer"})
    p = r.json()
    assert p["outcome"] == "UNSUPPORTED_REQUEST"
    texts = [(c.get("display_text") or c.get("text") or "") for c in p["claims"]]
    expected = (
        "I can help with cited incident evidence. You can ask who owned checkout at a specific UTC time "
        "or what the checkout timeout runbook recommends. If you're unsure how to phrase your question, "
        "tell me what you're investigating and I'll help narrow it down."
    )
    assert expected in texts
    assert len(texts) == len(set(texts))

    # Fallback inside a conversation must not be repeated across claim and safe_next_step.
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    conv = client.post("/ask", headers=headers, json={
        "question": "What is your name?", "demo_persona": "on_call_engineer",
    }).json()
    cid = conv["conversation_id"]
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assistants = [m for m in reopened["messages"] if m["role"] == "assistant"]
    assert len(assistants) == 1
    assert assistants[0]["content"] == expected
    assert assistants[0]["content"].count("I can help with cited incident evidence.") == 1


def test_conversation_titles_stable_truncated_duplicate_allowed_and_metadata(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    first_q = "  Can I roll back?" + (" extra context " * 10)
    expected_title = " ".join(first_q.strip().split())[:77].rstrip() + "..."

    conv1 = client.post("/ask", headers=headers, json={
        "question": first_q, "demo_persona": "on_call_engineer",
    }).json()
    cid1 = conv1["conversation_id"]
    # Follow-up must not rename the conversation and must preserve title.
    client.post("/ask", headers=headers, json={
        "conversation_id": cid1, "demo_persona": "on_call_engineer",
        "question": "Can I roll back?",
    })

    conv2 = client.post("/ask", headers=headers, json={
        "question": "Can I roll back?", "demo_persona": "on_call_engineer",
    }).json()
    cid2 = conv2["conversation_id"]
    assert cid1 != cid2

    # An unsaved conversation with zero user messages is never auto-created or returned in list.
    empty_resp = client.post("/conversations", headers=headers, json={"persona": "on_call_engineer"})
    assert empty_resp.status_code == 201
    empty_id = empty_resp.json()["conversation_id"]

    listed = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    ids = [c["conversation_id"] for c in listed]
    assert empty_id not in ids
    assert cid1 in ids and cid2 in ids
    row1 = next(c for c in listed if c["conversation_id"] == cid1)
    row2 = next(c for c in listed if c["conversation_id"] == cid2)
    assert row1["first_question"] == expected_title
    assert row2["first_question"] == "Can I roll back?"
    assert row1["message_count"] == 4 and row2["message_count"] == 2
    r1_open = client.get(f"/conversations/{cid1}?persona=on_call_engineer", headers=headers).json()
    last1 = [m for m in r1_open["messages"] if m["role"] in {"user", "assistant"}][-1]
    assert row1["preview"] == last1["content"][:160]
    assert row1["created_at"] and row1["updated_at"]
    assert row2["created_at"] and row2["updated_at"]

    # Repeating the exact same title for a third conversation is allowed and keyed by its own ID.
    conv3 = client.post("/ask", headers=headers, json={
        "question": "Can I roll back?", "demo_persona": "on_call_engineer",
    }).json()
    cid3 = conv3["conversation_id"]
    assert cid3 not in {cid1, cid2}
    listed_again = client.get("/conversations?persona=on_call_engineer", headers=headers).json()["conversations"]
    by_id = {c["conversation_id"]: c for c in listed_again}
    assert by_id[cid2]["first_question"] == "Can I roll back?"
    assert by_id[cid3]["first_question"] == "Can I roll back?"
    assert by_id[cid2]["conversation_id"] != by_id[cid3]["conversation_id"]
    # Reopening by conversation ID returns each conversation's own messages only.
    r1 = client.get(f"/conversations/{cid1}?persona=on_call_engineer", headers=headers).json()
    assert r1["messages"][0]["content"] == first_q
    r3 = client.get(f"/conversations/{cid3}?persona=on_call_engineer", headers=headers).json()
    assert r3["messages"][0]["content"] == "Can I roll back?"


def test_rollback_clarification_with_service_hint_continues_to_incident_resolution(client):
    headers = {"X-Demo-Session": uuid.uuid4().hex}
    r1 = client.post("/ask", headers=headers, json={
        "question": "Can I roll back?", "demo_persona": "on_call_engineer",
    }).json()
    assert r1["outcome"] == "CLARIFICATION_NEEDED"
    cid = r1["conversation_id"]
    r2 = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "checkout around 2:45 a.m. UTC on 1 March 2026",
    }).json()
    assert r2["outcome"] == "CLARIFICATION_NEEDED"
    assert r2["conversation"]["pending_question"] == "Can I roll back?"
    assert "start a new question" not in json.dumps(r2).lower()


def test_rollback_clarification_end_to_end_requires_time_and_evidence(client):
    headers = {"X-Demo-Session": uuid.uuid4().hex}
    s1 = client.post("/ask", headers=headers, json={
        "question": "Can I roll back checkout?", "demo_persona": "on_call_engineer",
    }).json()
    assert s1["outcome"] == "CLARIFICATION_NEEDED"
    cid = s1["conversation_id"]
    s2 = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "No idea.",
    }).json()
    assert s2["outcome"] == "CLARIFICATION_NEEDED"
    assert "start a new question" not in json.dumps(s2).lower()
    # No record-specific leakage and no authorization claim.
    lower = json.dumps(s2).lower()
    assert "rollback is authorized" not in lower
    assert "you can roll back" not in lower
    assert "inc-104" not in lower and "inc-200" not in lower
    assert "matching incident" not in lower

    s3 = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "INC-104",
    }).json()
    assert s3["outcome"] == "CLARIFICATION_NEEDED"
    assert s3["conversation"]["pending_missing"] == "action_time"
    assert s3["conversation"]["pending_question"] == "Can I roll back checkout?"

    # Without revocation (02:50) rollback is approved with grant citation.
    s4_ok = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "2:50 a.m. UTC on 1 March 2026",
    }).json()
    assert s4_ok["outcome"] == "ANSWERED" and s4_ok["complete"] is True
    assert "INC-104" in _display(s4_ok)
    assert _cites(s4_ok) == ["APR-INC104-ROLLBACK@v1#grant"]

    # Fresh conversation for post-revocation (03:10) asks revocation not authorized.
    r1 = client.post("/ask", headers=headers, json={
        "question": "Can I roll back checkout for INC-104?", "demo_persona": "on_call_engineer",
    }).json()
    assert r1["outcome"] == "CLARIFICATION_NEEDED"
    rcid = r1["conversation_id"]
    r2 = client.post("/ask", headers=headers, json={
        "conversation_id": rcid, "demo_persona": "on_call_engineer",
        "question": "3:10 a.m. UTC on 1 March 2026",
    }).json()
    assert r2["outcome"] == "ANSWERED" and "not authorized" in json.dumps(r2).lower()
    assert _cites(r2) == ["APR-INC104-ROLLBACK-REV@v1#revocation"]


def test_closeout_rollback_clarification_full_no_leak_flow(client):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    original = "Can I roll back?"

    first = client.post("/ask", headers=headers, json={
        "demo_persona": "on_call_engineer", "question": original,
    }).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED" and first["complete"] is False
    cid = first["conversation_id"]
    assert re.findall(r"\bINC-\d+\b", json.dumps(first)) == []
    assert "apr-" not in json.dumps(first).lower()
    assert "matching incident" not in json.dumps(first).lower()
    assert "authorized" not in json.dumps(first).lower()
    initial_msg = first["claims"][0]["display_text"] if first["claims"] else first["unresolved"][0]["reason"]
    assert "incident id" in initial_msg.lower()
    assert initial_msg.count("?") == 1

    unknown = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "No idea",
    }).json()
    assert unknown["outcome"] == "CLARIFICATION_NEEDED" and unknown["complete"] is False
    assert unknown["conversation_id"] == cid
    assert unknown["conversation"]["pending_question"] == original
    assert unknown["conversation"]["pending_missing"] == "incident_id"
    assert re.findall(r"\bINC-\d+\b", json.dumps(unknown)) == []
    unknown_msg = unknown["claims"][0]["display_text"]
    assert unknown_msg != initial_msg
    assert unknown_msg.lower().startswith("no problem")
    assert unknown_msg.count("?") == 1
    assert "service" in unknown_msg.lower() or "utc" in unknown_msg.lower()
    for banned in ("start a new question", "provide the missing detail", "matching incident"):
        assert banned not in unknown_msg.lower()
    # Single rendered assistant message content (no duplicated unresolved footer text).
    assert unknown["safe_next_step"] == unknown_msg

    # Partial hint (affected service) continues pending clarification without verbatim repeat or leakage.
    hint = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "checkout",
    }).json()
    assert hint["outcome"] == "CLARIFICATION_NEEDED"
    assert hint["conversation_id"] == cid
    assert hint["conversation"]["pending_question"] == original
    assert hint["conversation"]["pending_missing"] == "incident_id"
    assert hint["conversation_context"].get("service_id") == "checkout"
    hint_text = hint["claims"][0]["display_text"] if hint["claims"] else hint["unresolved"][0]["reason"]
    assert "checkout" in hint_text.lower()
    assert re.findall(r"\bINC-\d+\b", json.dumps(hint)) == []

    # Supplying incident ID moves clarification to time-dependent action time, still not authorization.
    inc_reply = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "INC-104",
    }).json()
    assert inc_reply["outcome"] == "CLARIFICATION_NEEDED"
    missing_list = [u.get("missing") for u in inc_reply["unresolved"]]
    assert "action_time" in missing_list
    assert inc_reply["conversation"]["pending_missing"] == "action_time"
    assert inc_reply["conversation"]["pending_question"] == original
    assert "you can roll back" not in json.dumps(inc_reply).lower()
    assert all(not c["citations"] for c in inc_reply["claims"])

    # Adequate context (incident + UTC action time) resolves original rollback intent from published evidence.
    final = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "2026-03-01T02:50:00Z",
    }).json()
    assert final["outcome"] == "ANSWERED" and final["complete"] is True
    assert final["conversation"]["pending_question"] is None
    assert final["conversation"]["pending_missing"] is None
    assert _cites(final) == ["APR-INC104-ROLLBACK@v1#grant"]
    final_text = _display(final).lower()
    assert "approval" in final_text or "grant" in final_text
    assert "executed" not in final_text or "not executed" in final_text or "never" in final_text

    # Other unknown replies never create empty conversations or leak IDs.
    t2 = uuid.uuid4().hex
    h2 = {"X-Demo-Session": t2}
    f2 = client.post("/ask", headers=h2, json={"demo_persona": "on_call_engineer", "question": original}).json()
    u2 = client.post("/ask", headers=h2, json={
        "conversation_id": f2["conversation_id"], "demo_persona": "on_call_engineer", "question": "I'm not sure",
    }).json()
    assert u2["conversation_id"] == f2["conversation_id"]
    assert u2["conversation"]["pending_question"] == original
    listed = client.get("/conversations?persona=on_call_engineer", headers=h2).json()["conversations"]
    assert len(listed) == 1


@pytest.mark.parametrize("persona", ["public", "discover_only_engineer"])
def test_closeout_rollback_clarification_and_answer_respect_access_boundaries(client, persona):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    first = client.post("/ask", headers=headers, json={"demo_persona": persona, "question": "Can I roll back?"}).json()
    assert first["outcome"] == "CLARIFICATION_NEEDED"
    assert re.findall(r"\bINC-\d+\b", json.dumps(first)) == []
    cid = first["conversation_id"]
    unknown = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": persona, "question": "No idea.",
    }).json()
    assert unknown["outcome"] == "CLARIFICATION_NEEDED"
    assert re.findall(r"\bINC-\d+\b", json.dumps(unknown)) == []

    # Full context but unauthorized/discover-only persona: no approval citations or grant text leaked.
    restricted = client.post("/ask", headers=headers, json={
        "demo_persona": persona,
        "question": "Can I roll back INC-104 at 2026-03-01T02:50:00Z for checkout?",
    }).json()
    assert restricted["outcome"] in {"ACCESS_REQUIRED", "INSUFFICIENT_EVIDENCE"}
    assert _cites(restricted) == []
    dump = json.dumps(restricted)
    assert "APR-" not in dump
    assert "not authorized" not in dump.lower() or "authorized" not in restricted["claims"][0]["text"].lower()


def test_closeout_rollback_insufficient_evidence_no_fabricated_approval(client):
    p = client.post("/ask", json={
        "question": "Can I roll back INC-999 at 2026-03-01T02:50:00Z for checkout?",
        "demo_persona": "on_call_engineer",
    }).json()
    assert p["outcome"] in {"INSUFFICIENT_EVIDENCE", "UNVERIFIED", "ACCESS_REQUIRED"} or p["outcome"] != "ANSWERED"
    assert p["outcome"] != "ANSWERED"
    assert "APR-INC999" not in json.dumps(p)
    assert all(c["span_id"] != "grant" or "INC-999" in c["span_text"] for c in p["claims"] for c in c["citations"])
    lower = _display(p).lower()
    assert "can roll back" not in lower and "you may roll back" not in lower


@pytest.mark.parametrize("question", [
    "Who owned checkout?",
    "Who was the owner of checkout?",
    "Who owns checkout?",
])
def test_closeout_generic_ownership_uses_latest_record_with_explicit_caveat(client, question):
    token = uuid.uuid4().hex
    headers = {"X-Demo-Session": token}
    r = client.post("/ask", headers=headers, json={"question": question, "demo_persona": "on_call_engineer"})
    assert r.status_code == 200
    p = r.json()
    assert p["outcome"] == "ANSWERED" and p["complete"] is True
    assert len(p["claims"]) == 1 and p["unresolved"] == []
    claim = p["claims"][0]
    assert claim["claim_type"] == "ownership_at_time"
    assert "Team Green" in claim["display_text"]
    assert "latest recorded owner" in claim["display_text"].lower()
    assert "not ownership at an unspecified historical incident time" in claim["display_text"].lower()
    assert "published registry" in claim["display_text"].lower()
    assert "3:00 a.m. UTC on 1 March 2026" in claim["display_text"]
    assert "9999-12-31" not in json.dumps(p)
    assert "event_time" not in claim["relevant_times"]
    assert claim["basis"]["effective_from"] == "2026-03-01T03:00:00Z"
    assert p["basis"]["time_view"] == "latest_available"
    assert p["basis"]["as_known_at"] is None and p["basis"]["snapshot_at"] is None
    assert _cites(p) == ["REG-CHECKOUT@v2#owner_row"]
    cit = claim["citations"][0]
    assert cit["span_text"].startswith("REG-CHECKOUT,v2,owner_row,checkout,Team Green")
    assert cit["locator"]
    assert p["conversation"]["pending_question"] is None
    assert p["conversation"]["pending_missing"] is None

    reopened = client.get(f"/conversations/{p['conversation_id']}?persona=on_call_engineer", headers=headers).json()
    stored = reopened["messages"][1]
    assert stored["claims"][0]["display_text"] == claim["display_text"]
    assert stored["claims"][0]["citations"] == claim["citations"]
    assert stored["content"] == claim["display_text"]


@pytest.mark.parametrize("question", [
    "Who owned checkout during INC-104?",
    "Who owned checkout during the incident?",
    "Who owned checkout at the incident time?",
    "Who owned checkout during the outage?",
    "Who owned checkout at 02:14?",
])
def test_closeout_incident_specific_ownership_still_clarifies_without_inferring_time(client, question):
    headers = {"X-Demo-Session": uuid.uuid4().hex}
    p = client.post("/ask", headers=headers, json={"question": question, "demo_persona": "on_call_engineer"}).json()
    assert p["outcome"] == "CLARIFICATION_NEEDED" and p["complete"] is False
    assert p["unresolved"][0]["missing"] == "event_time"
    assert _cites(p) == []
    assert "Team Green" not in _display(p) and "Team Blue" not in _display(p)
    assert "check the latest record" in p["safe_next_step"].lower()
    assert p["conversation"]["pending_question"] == question
    assert p["conversation"]["pending_missing"] == "event_time"


def test_closeout_generic_ownership_access_and_temporal_semantics_preserved(client):
    # no_discover never receives latest owner or citations.
    pub = client.post("/ask", json={"question": "Who owned checkout?", "demo_persona": "public"}).json()
    assert pub["outcome"] != "ANSWERED"
    assert _cites(pub) == []
    assert "Team Green" not in json.dumps(pub) and "Team Blue" not in json.dumps(pub)

    disc = client.post("/ask", json={"question": "Who owned checkout?", "demo_persona": "discover_only_engineer"}).json()
    assert disc["outcome"] != "ANSWERED"
    assert _cites(disc) == []
    assert "Team Green" not in json.dumps(disc) and "Team Blue" not in json.dumps(disc)

    # Historical ownership at explicit time is unchanged.
    hist = client.post("/ask", json={
        "question": "Who owned checkout at 2026-03-01T02:14:00Z?", "demo_persona": "on_call_engineer",
    }).json()
    assert hist["outcome"] == "ANSWERED"
    assert "Team Blue" in _display(hist) and "Team Green" not in _display(hist)
    assert _cites(hist) == ["REG-CHECKOUT@v1#owner_row"]
    assert hist["claims"][0]["relevant_times"]["event_time"] == "2026-03-01T02:14:00Z"

    # Bitemporal revision-pinned lookup: as-known cutoff cannot use later-published v2.
    bitemp = client.post("/ask", json={
        "question": "Who owned checkout at 2026-03-01T02:14:00Z as known at 2026-03-01T02:20:00Z?",
        "demo_persona": "on_call_engineer",
        "event_time": "2026-03-01T02:14:00Z",
        "as_known_at_utc": "2026-03-01T02:20:00Z",
        "time_view": "as_known_at_T",
    }).json()
    assert bitemp["outcome"] == "ANSWERED"
    assert _cites(bitemp) == ["REG-CHECKOUT@v1#owner_row"]
    assert bitemp["basis"]["as_known_at"] == "2026-03-01T02:20:00Z"
    assert bitemp["claims"][0]["relevant_times"]["event_time"] == "2026-03-01T02:14:00Z"


def test_closeout_claim_level_citation_and_diagnostics_ui_contract(client):
    page = client.get("/").text
    assert ".claim-part{display:block" in page
    loop_pos = page.index("for (const c of claimList)")
    btn_pos = page.index("part.appendChild(btn)")
    assert loop_pos < btn_pos, "citation buttons are appended inside each claim's own block"
    assert "citationRevisions[label] = revId" in page
    assert "function showCitation(label, cit)" in page
    assert "'Source: ' + (cit.source_id" in page
    assert "' · Version: ' + (cit.version_id" in page
    assert "' · Span: ' + (cit.span_id" in page
    assert "' · Published revision: '" in page
    assert "'Locator: ' + cit.locator" in page
    assert "span.textContent = cit.span_text" in page
    assert "function appendImpactNote(container, basis)" in page
    assert "appendImpactNote(bubble, msg.basis)" in page
    assert "appendImpactNote(assistant, basis)" in page
    # Diagnostics stay collapsed inside per-message <details> without forced open state.
    assert "details.className = 'answer-diagnostics'" in page
    assert "details.open = true" not in page
    assert "summary.textContent = 'Answer diagnostics (this response only)'" in page
