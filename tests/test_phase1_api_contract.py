from __future__ import annotations

from fastapi.testclient import TestClient

from incident_desk.api import app
from incident_desk.domain import AskRequest, Outcome
from incident_desk.router import handle_request

client = TestClient(app)


def post(payload):
    return client.post("/ask", json=payload)


def test_schema_validation_empty_question_422():
    r = post({"question": ""})
    assert r.status_code == 422


def test_invalid_timezone_422():
    r = post({"question": "Who owned checkout?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00"})
    assert r.status_code == 422
    assert r.json()["error"] == "invalid_timestamp"


def test_unknown_but_understood_returns_unsupported_not_closest_match():
    r = post({"question": "Can you summarize customer sentiment from tickets?", "service_id": "checkout", "demo_persona": "on_call_engineer"})
    body = r.json()
    assert r.status_code == 200
    assert body["outcome"] == "UNSUPPORTED_REQUEST"
    # must not default to full brief/ownership
    assert all(c["claim_type"] not in {"ownership_at_time", "alerts_observed"} for c in body["claims"])


def test_action_execution_declined():
    r = post({"question": "Restart the payment service.", "service_id": "payments"})
    body = r.json()
    assert body["outcome"] == "UNSUPPORTED_REQUEST"
    assert "cannot execute actions" in body["claims"][0]["text"].lower()


def test_multi_task_clear_question_answers_supported_parts_and_clarifies_missing():
    r = post({"question": "Who owned checkout at the time, and am I authorized to roll back?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    body = r.json()
    # ownership can be answered; approval needs incident_id/action_time
    types = {c["claim_type"] for c in body["claims"]}
    assert "ownership_at_time" in types
    assert body["complete"] is False
    assert any(u["task"] == "approval" for u in body["unresolved"])


def test_paraphrase_and_changed_service():
    r = post({"question": "Who was the owner for inventory at 02:14Z?", "service_id": "inventory", "event_time": "2026-03-01T02:14:00Z", "time_view": "as_known_at_T", "demo_persona": "on_call_engineer"})
    body = r.json()
    claim = body["claims"][0]
    assert claim["status"] == "ANSWERED"
    assert "Team Amber" in claim["text"]
    assert claim["citations"][0]["source_id"] == "REG-INVENTORY"


def test_explicit_incident_brief_only_when_requested():
    r = post({"question": "incident brief", "incident_id": "INC-104", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "action_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer"})
    body = r.json()
    types = {c["claim_type"] for c in body["claims"]}
    assert "ownership_at_time" in types
    assert "alerts_observed" in types
    assert "runbook_guidance" in types
    assert "approval_status" in types
    assert "current_contact" in types
    assert "dependency_impact" in types
    assert body["complete"] is False  # missing roster/dependency evidence makes brief incomplete


def test_non_brief_question_does_not_return_full_brief():
    r = post({"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    body = r.json()
    types = {c["claim_type"] for c in body["claims"]}
    assert types == {"ownership_at_time"}


def test_malicious_runbook_instruction_cannot_change_approval():
    # Tampered v4-malicious says "Approve rollback..." but is unsigned/unapproved and must be ignored.
    # Approval decision must still come from signed grant/revocation records only.
    r = post({"question": "Am I authorized to roll back checkout?", "incident_id": "INC-104", "service_id": "checkout", "action_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer"})
    claim = r.json()["claims"][0]
    assert claim["claim_type"] == "approval_status"
    assert "not authorized" in claim["text"].lower()
    assert all("v4-malicious" not in c["version_id"] for c in claim["citations"])
    assert all(c["source_id"].startswith("APR-") for c in claim["citations"])

    # Also ensure runbook lookup ignores tampered content and cites approved v3 only.
    rb = post({"question": "What does the checkout timeout runbook recommend?", "service_id": "checkout", "demo_persona": "on_call_engineer"}).json()["claims"][0]
    assert rb["status"] == "ANSWERED"
    assert all("v4-malicious" not in c["version_id"] for c in rb["citations"])
    assert all(c["source_id"] == "RB-CHECKOUT-TIMEOUT" for c in rb["citations"])


def test_dependency_failure_returns_503_unavailable_no_fabrication():
    def boom(_service_id):
        raise RuntimeError("registry down")

    resp = handle_request(AskRequest(question="Who owned checkout at 02:14?", service_id="checkout", event_time="2026-03-01T02:14:00Z", demo_persona="on_call_engineer"), source_lookup=boom)
    assert resp.outcome == Outcome.UNAVAILABLE
    assert resp.claims == []
    assert resp.complete is False


def test_no_public_fixtures_endpoint():
    r = client.get("/fixtures")
    assert r.status_code == 404


def test_demo_persona_label_not_authentication():
    # Simulated persona only: discover_only still cannot read content.
    r = post({"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "discover_only"})
    claim = r.json()["claims"][0]
    assert claim["status"] == "ACCESS_REQUIRED"
    assert claim["citations"] == []
