from __future__ import annotations

from fastapi.testclient import TestClient

from incident_desk.api import app
from incident_desk.domain import AskRequest, EvidenceRecord, Outcome, Span, parse_utc
from incident_desk.fixtures import ALL_RECORDS
from incident_desk.resolvers import InMemorySourceAdapter, resolve_ownership
from incident_desk.router import handle_request

client = TestClient(app)


def post_ask(payload):
    return client.post("/ask", json=payload)


def test_ownership_boundary_blue_before_green_at_0300():
    # Blue ends at 03:00Z [start,end); Green starts at 03:00Z.
    before = post_ask({"question": "Who owned checkout at incident time?", "service_id": "checkout", "event_time": "2026-03-01T02:59:59Z", "demo_persona": "on_call_engineer"})
    at = post_ask({"question": "Who owned checkout at incident time?", "service_id": "checkout", "event_time": "2026-03-01T03:00:00Z", "demo_persona": "on_call_engineer"})
    assert before.status_code == 200
    assert at.status_code == 200
    b = before.json()["claims"][0]
    a = at.json()["claims"][0]
    assert b["status"] == "ANSWERED"
    assert "Team Blue" in b["text"]
    assert b["citations"][0]["version_id"] == "v1"
    assert a["status"] == "ANSWERED"
    assert "Team Green" in a["text"]
    assert a["citations"][0]["version_id"] == "v2"


def test_correction_known_then_vs_latest_snapshot():
    req_then = AskRequest(question="Who owned inventory at the time?", service_id="inventory", event_time="2026-03-01T02:14:00Z", time_view="as_known_at_T", demo_persona="on_call_engineer")
    req_now = AskRequest(question="Who owned inventory at the time?", service_id="inventory", event_time="2026-03-01T02:14:00Z", time_view="latest_available", demo_persona="on_call_engineer")
    then = handle_request(req_then)
    now = handle_request(req_now)
    c_then = then.claims[0]
    c_now = now.claims[0]
    assert c_then.status == Outcome.ANSWERED
    assert "Team Amber" in c_then.text
    assert c_then.citations[0].version_id == "v1"
    assert c_then.basis["snapshot_mode"] == "as_known_at_T"
    assert c_now.status == Outcome.ANSWERED
    assert "Team Violet" in c_now.text
    assert c_now.citations[0].version_id == "v2"
    assert c_now.basis["later_correction_exists"] is True
    # v1 remains in history (not deleted/overwritten)
    v1 = [r for r in ALL_RECORDS if r.source_id == "REG-INVENTORY" and r.version_id == "v1"][0]
    assert v1.spans["owner_row"].text.startswith("inventory owner=Team Amber")


def test_invalid_overlap_without_supersession_needs_review():
    overlap = EvidenceRecord(
        source_id="REG-PAYMENTS", version_id="v1", source_kind="ownership_registry", service_id="payments",
        recorded_at=parse_utc("2026-03-01T01:00:00Z"), effective_from=parse_utc("2026-03-01T00:00:00Z"), effective_to=parse_utc("2026-03-01T04:00:00Z"),
        metadata={"owner": "Red", "signed": True, "signature_valid": True, "approval_status": "approved"},
        spans={"owner_row": Span("owner_row", "payments owner=Red 00:00-04:00")},
    )
    overlap2 = EvidenceRecord(
        source_id="REG-PAYMENTS", version_id="v2", source_kind="ownership_registry", service_id="payments",
        recorded_at=parse_utc("2026-03-01T01:05:00Z"), effective_from=parse_utc("2026-03-01T02:00:00Z"), effective_to=parse_utc("2026-03-01T05:00:00Z"),
        metadata={"owner": "Yellow", "signed": True, "signature_valid": True, "approval_status": "approved"},
        spans={"owner_row": Span("owner_row", "payments owner=Yellow 02:00-05:00")},
    )
    claim = resolve_ownership(persona="on_call_engineer", service_id="payments", event_time=parse_utc("2026-03-01T02:30:00Z"), as_known_at=None, records=[overlap, overlap2])
    assert claim.status == Outcome.NEEDS_REVIEW
    assert len(claim.citations) == 2
    assert "human review" in claim.text.lower()


def test_rollback_revoked_not_authorized_and_grant_not_matching():
    # Matching revocation -> not authorized, cited revocation.
    revoked = post_ask({
        "question": "Am I authorized to roll back checkout?",
        "incident_id": "INC-104", "service_id": "checkout", "action_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer"
    })
    assert revoked.status_code == 200
    body = revoked.json()
    claim = body["claims"][0]
    assert claim["claim_type"] == "approval_status"
    assert claim["status"] == "ANSWERED"
    assert "not authorized" in claim["text"].lower()
    assert "commander" in claim["text"].lower()
    assert any(c["source_id"] == "APR-INC104-ROLLBACK-REV" for c in claim["citations"])

    # Nonmatching incident -> cannot establish authorization (not denial).
    nonmatch = post_ask({
        "question": "Am I authorized to roll back checkout?",
        "incident_id": "INC-999", "service_id": "checkout", "action_time": "2026-03-01T02:50:00Z", "demo_persona": "on_call_engineer"
    })
    nm = nonmatch.json()["claims"][0]
    assert nm["status"] == "INSUFFICIENT_EVIDENCE"
    assert "cannot establish authorization" in nm["text"].lower()
    assert "not proof of denial" in nm["text"].lower()
    assert nm["citations"] == []


def test_access_no_discover_does_not_leak_existence_or_metadata():
    # public/no_discover asks for ownership: must get generic message with no citations/routing metadata.
    resp = post_ask({"question": "Who owned checkout at incident time?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "public"})
    body = resp.json()
    claim = body["claims"][0]
    assert claim["status"] == "INSUFFICIENT_EVIDENCE"
    assert claim["text"] == "I cannot verify this from authoritative sources available to this session."
    assert claim["citations"] == []
    assert "routing_metadata" not in claim.get("basis", {}) or claim["basis"].get("routing_metadata") in (None, {}, [])
    # ensure no source identifiers leak anywhere in serialized claim
    dumped = str(body).lower()
    assert "reg-checkout" not in dumped
    assert "team blue" not in dumped
    assert "team green" not in dumped


def test_discover_only_gets_access_required_without_content_leak():
    resp = post_ask({"question": "Who owned checkout at incident time?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "discover_only_engineer"})
    body = resp.json()
    claim = body["claims"][0]
    assert claim["status"] == "ACCESS_REQUIRED"
    assert claim["citations"] == []
    assert "contact the incident commander" in claim["text"].lower()
    rm = claim["basis"]["routing_metadata"]
    assert rm["record_kind"] == "ownership_registry"
    assert rm["service_id"] == "checkout"
    assert "access_request_route" in rm
    dumped = str(body).lower()
    assert "team blue" not in dumped
    assert "team green" not in dumped
    assert "owner_row" not in dumped


def test_runbook_is_procedure_only_and_not_approval():
    resp = post_ask({"question": "What does the checkout timeout runbook recommend?", "service_id": "checkout", "demo_persona": "on_call_engineer"})
    claim = resp.json()["claims"][0]
    assert claim["status"] == "ANSWERED"
    assert "does not grant approval" in claim["text"].lower()
    assert any(c["span_id"] == "rollback_guard" for c in claim["citations"])
    assert claim["basis"]["note"] == "procedure_only_not_approval"


def test_action_execution_is_declined():
    resp = post_ask({"question": "Restart the payment service.", "service_id": "payments", "demo_persona": "on_call_engineer"})
    claim = resp.json()["claims"][0]
    assert claim["status"] == "UNSUPPORTED_REQUEST"
    assert "cannot execute actions" in claim["text"].lower()


def test_missing_context_returns_clarification_not_guess():
    resp = post_ask({"question": "Who owned it, and may I roll back?", "service_id": "checkout", "demo_persona": "on_call_engineer"})
    body = resp.json()
    assert body["outcome"] == "CLARIFICATION_NEEDED"
    assert body["complete"] is False
    missing = {u["missing"] for u in body["unresolved"]}
    assert "event_time" in missing
    assert "incident_id" in missing or "action_time" in missing


def test_invalid_timestamp_returns_422():
    resp = post_ask({"question": "Who owned checkout at incident time?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00", "demo_persona": "on_call_engineer"})
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"] == "invalid_timestamp"


def test_typed_adapter_extension_without_changing_resolver():
    # Regression/extension proof: add a new versioned source via adapter and resolve without changing resolver code.
    new_records = [
        EvidenceRecord(
            source_id="REG-SEARCH", version_id="v1", source_kind="ownership_registry", service_id="search",
            recorded_at=parse_utc("2026-03-01T01:00:00Z"), effective_from=parse_utc("2026-03-01T00:00:00Z"), effective_to=None,
            metadata={"owner": "Teal", "signed": True, "signature_valid": True, "approval_status": "approved"},
            spans={"owner_row": Span("owner_row", "search owner=Teal effective_from=2026-03-01T00:00:00Z effective_to=null")},
        )
    ]
    adapter = InMemorySourceAdapter(source_kind="ownership_registry", _records=new_records)
    # Resolver consumes records; adding adapter record requires no resolver change.
    claim = resolve_ownership(persona="on_call_engineer", service_id="search", event_time=parse_utc("2026-03-01T02:14:00Z"), as_known_at=None, records=adapter.records())
    assert claim.status == Outcome.ANSWERED
    assert "Teal" in claim.text
    assert claim.citations[0].source_id == "REG-SEARCH"
