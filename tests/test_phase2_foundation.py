from __future__ import annotations

from fastapi.testclient import TestClient

from incident_desk.api import app
from incident_desk.domain import AskRequest, EvidenceRecord, Outcome, Span, parse_utc
from incident_desk.fixtures import ALL_RECORDS
from incident_desk.router import handle_request

client = TestClient(app)


def post(payload):
    return client.post("/ask", json=payload)


def test_unknown_persona_fails_closed_no_oncall_leak():
    # Typo/unknown persona must not get on-call access.
    r = post({"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "admin"})
    body = r.json()
    claim = body["claims"][0]
    assert claim["status"] == "INSUFFICIENT_EVIDENCE"
    assert claim["citations"] == []
    dumped = str(body).lower()
    assert "team blue" not in dumped
    assert "reg-checkout" not in dumped


def test_missing_signature_valid_is_not_authoritative():
    bad = [EvidenceRecord(
        source_id="REG-SEARCH", version_id="v1", source_kind="ownership_registry", service_id="search",
        recorded_at=parse_utc("2026-03-01T01:00:00Z"), effective_from=parse_utc("2026-03-01T00:00:00Z"), effective_to=None,
        metadata={"owner": "Team Teal", "signed": True, "approval_status": "approved"},  # signature_valid missing
        spans={"owner_row": Span("owner_row", "search owner=Team Teal effective_from=2026-03-01T00:00:00Z effective_to=null")},
    )]
    claim = handle_request(
        AskRequest(question="Who owned search at 02:14?", service_id="search", event_time="2026-03-01T02:14:00Z", demo_persona="on_call_engineer"),
        records=bad,
    ).claims[0]
    assert claim.status == Outcome.INSUFFICIENT_EVIDENCE
    assert claim.citations == []


def test_citation_resolution_uses_same_record_set_as_answer():
    # Answer comes from a custom record set; citation text must resolve from that same set, not global fixtures.
    custom = [EvidenceRecord(
        source_id="REG-CHECKOUT", version_id="v1", source_kind="ownership_registry", service_id="checkout",
        recorded_at=parse_utc("2026-02-20T09:00:00Z"), effective_from=parse_utc("2025-01-01T00:00:00Z"), effective_to=parse_utc("2026-03-01T03:00:00Z"),
        metadata={"owner": "Team Blue", "signed": True, "approved": True, "signature_valid": True, "approval_status": "approved"},
        spans={"owner_row": Span("owner_row", "CUSTOM checkout owner=Team Blue effective_from=2025-01-01T00:00:00Z effective_to=2026-03-01T03:00:00Z (signed, approved)", "row:custom")},
    )]
    resp = handle_request(
        AskRequest(question="Who owned checkout at 02:14?", service_id="checkout", event_time="2026-03-01T02:14:00Z", demo_persona="on_call_engineer"),
        records=custom,
    )
    assert resp.claims[0].status == Outcome.ANSWERED
    # use direct handler result shape; hydration must use resolved_records only
    payload = resp.to_dict()
    # simulate API citation hydration logic
    from incident_desk.access import access_decision
    index = {(r.source_id, r.version_id): r for r in (resp.resolved_records or [])}
    for c in payload["claims"]:
        for cit in c.get("citations", []):
            rec = index.get((cit["source_id"], cit["version_id"]))
            if rec and rec.spans.get(cit["span_id"]) and access_decision("on_call_engineer", rec).can_read:
                cit["span_text"] = rec.spans[cit["span_id"]].text
    assert payload["claims"][0]["citations"][0]["span_text"].startswith("CUSTOM checkout owner=Team Blue")


def test_mixed_answered_and_missing_parts_not_marked_complete():
    # Brief asks for owner/alerts/runbook/approval/contact/dependencies; some are missing/gaps.
    r = post({"question": "incident brief", "incident_id": "INC-104", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "action_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer"})
    body = r.json()
    assert body["complete"] is False
    statuses = {c["status"] for c in body["claims"]}
    assert "ANSWERED" in statuses
    assert "INSUFFICIENT_EVIDENCE" in statuses
    types = {c["claim_type"] for c in body["claims"]}
    assert "current_contact" in types
    assert "dependency_impact" in types
    assert "approval_status" in types


def test_incident_brief_cannot_be_complete_when_required_parts_missing():
    # Even when core evidence exists, missing contact/dependency slots keep brief incomplete.
    r = post({"question": "incident brief", "incident_id": "INC-104", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "action_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer"})
    body = r.json()
    assert body["complete"] is False
    gap_types = {c["claim_type"] for c in body["claims"] if c["status"] != "ANSWERED"}
    assert {"current_contact", "dependency_impact"}.issubset(gap_types)


def test_team_names_used_in_fixture_values():
    owners = {r.metadata.get("owner") for r in ALL_RECORDS if r.source_kind == "ownership_registry"}
    assert {"Team Blue", "Team Green", "Team Amber", "Team Violet"}.issubset(owners)
    assert not {"Blue", "Green", "Amber", "Violet"} & owners
