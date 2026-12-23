"""Migrated from original prototype tests (git HEAD:tests/test_main.py).

Migration map (meaningful behavioral checks preserved):
- C2 Team Blue @02:14Z => ANSWERED ownership, cites Team Blue signed registry evidence.
- C3 Team Green @03:10Z => ANSWERED ownership, cites Team Green signed registry evidence.
- +01:00 offset equivalent to 03:10Z => Team Green.
- C5/no interval => INSUFFICIENT_EVIDENCE (no fabricated owner).
- Overlap => NEEDS_REVIEW, no chosen owner.
- C16 interval independence/boundary [start,end): 02:14/02:55 Team Blue, 03:00 Team Green.
- Access: public/no-discover => INSUFFICIENT_EVIDENCE generic, no existence/source leak.
- discover-only => ACCESS_REQUIRED, approved commander route, no content leak.
- authorized on-call => ANSWERED with permitted citation.
- approval revoked-before-action => not authorized / cited revocation (was previously ambiguous in prototype).
- role gate: public cannot see owner/source IDs.
- dependency question remains unsupported as causal failure claim in this slice (no fabricated "payments failing" claim).

Obsolete assertions (explicitly retired, not silently renamed around):
- Old import surface (`OWNSHIP_EVENTS`, `build_brief`, `resolve_owner_at_T`) replaced by package API; behavior covered via /ask + resolver tests.
- Old response schema (`overall_status`, `label`, `evidence` string) replaced by reviewed contract (`outcome`, typed `claims[]`, `citations[]`, `basis`, `unresolved`, `safe_next_step`).
- Old field names `service/incident_time/viewer/view/proposed_action` accepted as aliases but canonical names are `service_id/event_time/demo_persona/action_time/time_view/action`.
- Old fixture IDs (S-REG-BLUE-001/...) replaced by versioned canonical fixture IDs (REG-CHECKOUT v1/v2) aligned to current decision; behavior (Team Blue before 03:00Z, Team Green at/after) preserved.
- Prototype "rollback approval granted" ambiguous assertion retired; replaced by explicit revocation-match and nonmatch tests (cannot infer grant from presence alone).
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from incident_desk.api import app
from incident_desk.domain import Outcome, parse_utc
from incident_desk.fixtures import OWNERSHIP_REGISTRY
from incident_desk.resolvers import resolve_ownership

client = TestClient(app)


def _post(payload):
    return client.post("/ask", json=payload)


def _ownership_claim(body):
    return next(c for c in body["claims"] if c["claim_type"] == "ownership_at_time")


def test_c2_blue_at_0214():
    r = _post({"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    assert r.status_code == 200
    body = r.json()
    assert body["outcome"] == "ANSWERED"
    claim = _ownership_claim(body)
    assert claim["status"] == "ANSWERED"
    assert "Team Blue" in claim["text"]
    assert claim["citations"][0]["source_id"] == "REG-CHECKOUT"
    assert claim["citations"][0]["version_id"] == "v1"
    assert claim["citations"][0]["span_id"] == "owner_row"


def test_c3_green_at_0310():
    r = _post({"question": "Who owned checkout at 03:10?", "service_id": "checkout", "event_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer"})
    body = r.json()
    claim = _ownership_claim(body)
    assert body["outcome"] == "ANSWERED"
    assert "Team Green" in claim["text"]
    assert claim["citations"][0]["version_id"] == "v2"


def test_green_at_offset_equivalent():
    r = _post({"question": "Who owned checkout at the time?", "service": "checkout", "incident_time": "2026-03-01T04:10:00+01:00", "viewer": "on_call"})
    claim = _ownership_claim(r.json())
    assert claim["status"] == "ANSWERED"
    assert "Team Green" in claim["text"]


def test_c5_no_interval_insufficient_evidence():
    claim = resolve_ownership(persona="on_call_engineer", service_id="checkout", event_time=parse_utc("2024-01-01T00:00:00Z"), as_known_at=None, records=OWNERSHIP_REGISTRY)
    assert claim.status == Outcome.INSUFFICIENT_EVIDENCE
    assert claim.citations == []


def test_overlap_needs_review_no_chosen_owner():
    overlap = OWNERSHIP_REGISTRY + [type(OWNERSHIP_REGISTRY[0])(
        source_id="REG-CHECKOUT", version_id="v-conflict", source_kind="ownership_registry", service_id="checkout",
        recorded_at=parse_utc("2026-03-01T02:30:00Z"), effective_from=parse_utc("2026-03-01T02:30:00Z"), effective_to=parse_utc("2026-03-01T04:00:00Z"),
        metadata={"owner": "Conflict", "signed": True, "signature_valid": True, "approval_status": "approved"},
        spans=OWNERSHIP_REGISTRY[0].spans,
    )]
    claim = resolve_ownership(persona="on_call_engineer", service_id="checkout", event_time=parse_utc("2026-03-01T03:15:00Z"), as_known_at=None, records=overlap)
    assert claim.status == Outcome.NEEDS_REVIEW
    assert "Conflict" not in claim.text or "Conflicting" in claim.text
    assert len(claim.citations) >= 2


def test_c16_boundary_independence():
    b_0214 = _ownership_claim(_post({"question":"Who owned checkout?","service_id":"checkout","event_time":"2026-03-01T02:14:00Z","demo_persona":"on_call"}).json())
    b_0255 = _ownership_claim(_post({"question":"Who owned checkout?","service_id":"checkout","event_time":"2026-03-01T02:55:00Z","demo_persona":"on_call"}).json())
    g_0300 = _ownership_claim(_post({"question":"Who owned checkout?","service_id":"checkout","event_time":"2026-03-01T03:00:00Z","demo_persona":"on_call"}).json())
    assert "Team Blue" in b_0214["text"]
    assert "Team Blue" in b_0255["text"]
    assert "Team Green" in g_0300["text"]


def test_c7_c24b_public_no_discover_no_leak():
    r = _post({"question":"What is the owner of checkout?","service_id":"checkout","event_time":"2026-03-01T02:14:00Z","demo_persona":"public"})
    body = r.json()
    assert body["outcome"] == "INSUFFICIENT_EVIDENCE"
    dumped = str(body).lower()
    assert "reg-checkout" not in dumped
    assert "blue" not in dumped
    assert "access_required" not in dumped


def test_c8_c24c_discover_only_access_required_no_content():
    r = _post({"question":"Who owned checkout?","service_id":"checkout","event_time":"2026-03-01T02:14:00Z","demo_persona":"discover_only_engineer"})
    body = r.json()
    claim = _ownership_claim(body)
    assert claim["status"] == "ACCESS_REQUIRED"
    assert claim["citations"] == []
    assert "incident commander" in claim["text"].lower()
    rm = claim["basis"]["routing_metadata"]
    assert rm["record_kind"] == "ownership_registry"
    assert "access_request_route" in rm
    dumped = str(body).lower()
    assert "blue" not in dumped and "green" not in dumped


def test_c9_authorized_reader_gets_citation():
    r = _post({"question":"Who owned checkout?","service_id":"checkout","event_time":"2026-03-01T02:14:00Z","demo_persona":"on_call_engineer"})
    claim = _ownership_claim(r.json())
    assert claim["status"] == "ANSWERED"
    assert claim["citations"]


def test_approval_revoked_before_action_not_authorized():
    r = _post({"question":"Am I authorized to roll back checkout?","incident_id":"INC-104","service_id":"checkout","action_time":"2026-03-01T03:10:00Z","demo_persona":"on_call_engineer"})
    body = r.json()
    claim = next(c for c in body["claims"] if c["claim_type"] == "approval_status")
    assert claim["status"] == "ANSWERED"
    assert "not authorized" in claim["text"].lower()
    assert any(c["source_id"] == "APR-INC104-ROLLBACK-REV" for c in claim["citations"])


def test_role_gate_public_cannot_gain_access_by_role_name_only():
    r = _post({"question":"Who owns checkout?","service":"checkout","incident_time":"2026-03-01T02:14:00Z","viewer":"public"})
    claim = _ownership_claim(r.json())
    assert claim["status"] == "INSUFFICIENT_EVIDENCE"
    assert "REG-CHECKOUT" not in str(claim)


def test_unsupported_why_not_causal_guess():
    r = _post({"question":"Why did payments fail?","service_id":"payments","demo_persona":"on_call"})
    body = r.json()
    assert body["outcome"] == "UNSUPPORTED_REQUEST"
    assert all("payments is failing" not in c["text"].lower() for c in body["claims"])

def test_blue_effective_from_canonical_boundary():
    # Canonical decision: Team Blue valid from 2025-01-01T00:00:00Z (start boundary inclusive).
    r = _post({"question":"Who owned checkout?","service_id":"checkout","event_time":"2025-01-01T00:00:00Z","demo_persona":"on_call_engineer"})
    claim = _ownership_claim(r.json())
    assert claim["status"] == "ANSWERED"
    assert "Team Blue" in claim["text"]
    assert claim["citations"][0]["version_id"] == "v1"
    # just before start is not covered
    claim2 = resolve_ownership(persona="on_call_engineer", service_id="checkout", event_time=parse_utc("2024-12-31T23:59:59Z"), as_known_at=None, records=OWNERSHIP_REGISTRY)
    assert claim2.status == Outcome.INSUFFICIENT_EVIDENCE
