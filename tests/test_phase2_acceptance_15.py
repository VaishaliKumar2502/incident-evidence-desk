from __future__ import annotations

import json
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
    assert client.post("/conversations", headers=h_a, json={"persona": "on_call_engineer"}).status_code == 201
    cid = client.get("/conversations?persona=on_call_engineer", headers=h_a).json()["conversations"][0]["conversation_id"]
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
    original = "Who owned checkout?"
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
    original = "Who owned checkout?"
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
    original = "Who owned checkout?"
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
    original = "Who owned checkout?"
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
    original = "Who owned checkout?"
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
    original = "Who owned checkout?"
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
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "Who owned checkout?",
    }).json()["outcome"] == "CLARIFICATION_NEEDED"
    pending_bad = client.post("/ask", headers=headers, json={
        "conversation_id": cid, "demo_persona": "on_call_engineer",
        "question": "2026-03-01T02:14:00",
    })
    assert pending_bad.status_code == 422
    assert pending_bad.json()["error"] == "invalid_timestamp"
    reopened = client.get(f"/conversations/{cid}?persona=on_call_engineer", headers=headers).json()
    assert [m["seq"] for m in reopened["messages"]] == [1, 2]
    assert reopened["pending_question"] == "Who owned checkout?"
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
        "conversation_id": cid, "demo_persona": "on_call_engineer", "question": "Who owned checkout?",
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
    original = "Who owned checkout?"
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
    original = "Who owned checkout?"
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
    original = "Who owned checkout?"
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
