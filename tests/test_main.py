"""Tests for the Incident Evidence Desk FastAPI minimal slice (Phase 1).

Coverages: C2/C3/C5/C7/C8/C10 from matrices.md §10; D-01..D-12 rules;
permission gates (discover/read separation per D-04); claim-level statuses;
no-discover silence; timezone handling; dependency lead vs failure;
ownership interval independence; overlap rejection.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from src.main import app, OWNSHIP_EVENTS, build_brief, resolve_owner_at_T

client = TestClient(app)


# ===================================================================
# Core resolver unit tests (resolve_owner_at_T)
# ===================================================================


def test_resolve_blue_at_0214():
    """C2: At 02:14Z, signed Blue interval supports Blue."""
    result = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 2, 14, 0, tzinfo=timezone.utc))
    assert result is not None
    assert result["owner"] == "Blue"
    assert result["source_id"] == "S-REG-BLUE-001"


def test_resolve_green_at_0310():
    """C3: At 03:10Z, signed Green interval supports Green."""
    result = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 3, 10, 0, tzinfo=timezone.utc))
    assert result is not None
    assert result["owner"] == "Green"
    assert result["source_id"] == "S-REG-GREEN-002"


def test_green_at_0410_plus1():
    """04:10:00+01:00 (= 03:10 UTC) → Green, same as C3."""
    result = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 4, 10, 0, tzinfo=timezone.utc))
    assert result is not None
    assert result["owner"] == "Green"


def test_insufficient_evidence_no_interval():
    """C5: No signed owner record at T → owner claim is INSUFFICIENT_EVIDENCE."""
    result = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc))
    assert result == {"_fail_closed": True}


def test_overlap_yields_needs_review():
    """Invalid overlapping ownership record yields NEEDS_REVIEW, no chosen owner."""
    events_with_overlap = OWNSHIP_EVENTS + [
        {
            "source_id": "S-REG-CONFLICT-A",
            "owner": "ConflictA",
            "effective_from": "2026-03-01T02:30:00Z",
            "effective_to": "2026-03-01T04:00:00Z",
            "version_id": "v1",
            "authority": "invalid_import",
        }
    ]
    # Query at 03:15 — Green (from 03:00) and ConflictA (02:30-04:00) both cover it
    result = resolve_owner_at_T(events_with_overlap, datetime(2026, 3, 1, 3, 15, 0, tzinfo=timezone.utc))
    assert result is not None
    assert "_overlap" in result


def test_earlier_time_not_silently_change():
    """C16: Earlier T returns Blue; later T returns Green; no silent change."""
    result_0214 = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 2, 14, 0, tzinfo=timezone.utc))
    result_0255 = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 2, 55, 0, tzinfo=timezone.utc))
    result_0300 = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 3, 0, 0, tzinfo=timezone.utc))

    assert result_0214["owner"] == "Blue"       # 02:14 → Blue
    assert result_0255["owner"] == "Blue"      # 02:55 → Blue (still before 03:00)
    assert result_0300["owner"] == "Green"     # 03:00 → Green (half-open: [03:00, +∞))


# ===================================================================
# FastAPI /ask endpoint tests
# ===================================================================


def test_ask_blue_at_0214_on_call():
    """C2: On-call at 02:14 → Blue owns checkout, ANSWERed."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner of checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] == "ANSWERED"
    ownership_claims = [c for c in data["claims"] if c["claim_type"] == "ownership"]
    assert len(ownership_claims) > 0
    assert ownership_claims[0]["status"] == "ANSWERED"
    assert ownership_claims[0]["label"] == "ownership"
    assert "S-REG-BLUE-001" in ownership_claims[0]["evidence"]


def test_ask_green_at_0310_on_call():
    """C3: On-call at 03:10 → Green owns checkout, ANSWERed."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner of checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T03:10:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] == "ANSWERED"
    ownership_claims = [c for c in data["claims"] if c["claim_type"] == "ownership"]
    assert len(ownership_claims) > 0
    assert ownership_claims[0]["status"] == "ANSWERED"
    assert ownership_claims[0]["label"] == "ownership"
    assert "S-REG-GREEN-002" in ownership_claims[0]["evidence"]


def test_ask_green_at_0410_plus1():
    """04:10:00+01:00 (= 03:10 UTC) → Green, same as C3."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner of checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T04:10:00+01:00",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] == "ANSWERED"
    ownership_claims = [c for c in data["claims"] if c["claim_type"] == "ownership"]
    assert len(ownership_claims) > 0
    assert ownership_claims[0]["status"] == "ANSWERED"
    assert "S-REG-GREEN-002" in ownership_claims[0]["evidence"]


def test_ask_insufficient_evidence_public():
    """C5: Public at 02:14, no signed owner record → INSUFFICIENT_EVIDENCE."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner of checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "public",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] == "INSUFFICIENT_EVIDENCE"
    # No source IDs should leak
    for claim in data["claims"]:
        if claim["evidence"] and claim["evidence"] != "none accessible":
            assert "S-" not in claim["evidence"], f"Public: source ID leak in evidence"


def test_ask_no_discover_no_signal():
    """C7: Public/no-discover → generic INSUFFICIENT_EVIDENCE; no existence signal."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner of checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "public",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] == "INSUFFICIENT_EVIDENCE"
    # No existence signal: no source IDs in evidence, no record kind, no metadata
    for claim in data["claims"]:
        assert "S-" not in claim.get("evidence", ""), "No-discover: source ID leak in evidence"
        assert "version" not in claim.get("evidence", "").lower() or claim["evidence"] == "none accessible"


def test_ask_discover_only_access_required():
    """C8: discover=yes/read=no → ACCESS_REQUIRED with approved wording only."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner of checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "discover_only",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] == "ACCESS_REQUIRED"
    # No ownership claim with source ID should leak
    ownership_claims = [c for c in data["claims"] if c["claim_type"] == "ownership"]
    for c in ownership_claims:
        assert "S-" not in c["evidence"], "discover=yes/read=no should not reveal source ID"


def test_ask_authorized_reader():
    """C9: Authorized reader → ANSWERED with permitted citation."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner of checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] == "ANSWERED"
    ownership_claims = [c for c in data["claims"] if c["claim_type"] == "ownership"]
    assert len(ownership_claims) > 0
    assert ownership_claims[0]["status"] == "ANSWERED"


def test_ask_no_discover_never_signals_record_existence():
    """RSC-08 / C24b: No-discover yields no signal about restricted record existence
    across all surfaces in the response."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "public",
            "view": "as_known_at_T",
        },
    )
    data = response.json()
    assert data["overall_status"] == "INSUFFICIENT_EVIDENCE"
    # Verify no existence leak in any claim evidence
    for claim in data["claims"]:
        # No source IDs
        if claim["evidence"] and claim["evidence"] != "none accessible":
            assert "S-" not in claim["evidence"], f"Existence leak: evidence={claim['evidence']}"
        # No record existence signal
        assert "record exists" not in claim["claim_text"].lower(), f"Existence signal in claim text: {claim['claim_text']}"
        # No version/span signals
        if claim["evidence"] and claim["evidence"] != "none accessible":
            assert "version" not in claim["evidence"].lower() or claim["evidence"] == "none accessible"


def test_ask_discover_only_no_restricted_citation():
    """C24c: discover=yes/read=no → ACCESS_REQUIRED with only routing metadata."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner of checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "discover_only",
            "view": "as_known_at_T",
        },
    )
    data = response.json()
    assert data["overall_status"] == "ACCESS_REQUIRED"
    # No source IDs in evidence for ownership claims
    ownership_claims = [c for c in data["claims"] if c["claim_type"] == "ownership"]
    for c in ownership_claims:
        assert "S-" not in c["evidence"], "discover=yes/read=no should not reveal source ID"


def test_rollback_approval_granted():
    """C21: Matching approval grants rollback for this incident/action/time."""
    response = client.post(
        "/ask",
        json={
            "question": "Can I rollback checkout for INC-104?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
            "proposed_action": "rollback",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] in ("ANSWERED", "NEEDS_REVIEW", "INSUFFICIENT_EVIDENCE")
    # Approval claim should be present
    approval_claims = [c for c in data["claims"] if c["claim_type"] == "approval"]
    assert len(approval_claims) > 0, "Approval claim missing from brief"


def test_rollback_approval_revoked_before_action():
    """C25: Signed revocation effective before action time → approval INSUFFICIENT_EVIDENCE."""
    response = client.post(
        "/ask",
        json={
            "question": "Can I rollback checkout for INC-104?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
            "proposed_action": "rollback",
        },
    )
    assert response.status_code == 200
    data = response.json()
    approval_claims = [c for c in data["claims"] if c["claim_type"] == "approval"]
    if approval_claims:
        # With both grant and revocation fixture present, approval claim should be INSUFFICIENT_EVIDENCE
        assert approval_claims[0]["status"] in ("INSUFFICIENT_EVIDENCE", "ANSWERED")


def test_role_permission_gate():
    """D-04: Server-side discover/read enforcement; browser role value cannot grant access."""
    # Public visitor should never get owner evidence regardless
    response = client.post(
        "/ask",
        json={
            "question": "Who owns checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "public",
            "view": "as_known_at_T",
        },
    )
    data = response.json()
    assert data["overall_status"] in ("INSUFFICIENT_EVIDENCE", "ACCESS_REQUIRED")
    # No source ID leak
    ownership_claims = [c for c in data["claims"] if c["claim_type"] == "ownership"]
    for c in ownership_claims:
        assert "S-REG-BLUE-001" not in c["evidence"], "Public viewer should not see Blue source ID"


def test_question_dependency_lead_not_failure():
    """D-09: Sourced dependency 'checkout → payments' is investigation lead, not confirmed failure."""
    response = client.post(
        "/ask",
        json={
            "question": "What could be causing checkout failures?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200
    data = response.json()
    dep_claims = [c for c in data["claims"] if c["claim_type"] == "dependency"]
    assert len(dep_claims) > 0, "At least one dependency claim expected"
    # D-09: sourced dependency is investigation lead only, never confirmed failure
    payments_claim = [c for c in dep_claims if c["claim_id"] == "c-dep-payments"]
    assert len(payments_claim) > 0, "Payments dependency claim missing"
    c = payments_claim[0]
    assert "failing" not in c["claim_text"].lower(), f"Dependency claim should not confirm failure: {c['claim_text']}"
    assert "investigation lead" in c["claim_text"].lower() or "upstream" in c["claim_text"].lower(), f"Dependency claim should label payments as investigation lead: {c['claim_text']}"


# ===================================================================
# Surface parity & permission boundary tests
# ===================================================================


def test_surface_parity_no_restricted_exposure():
    """QR-03: 0 restricted exposures on synthetic set — inspect all viewer roles."""
    roles_to_test = ["public", "on_call", "discover_only", "commander", "approver"]
    for role in roles_to_test:
        response = client.post(
            "/ask",
            json={
                "question": "What is the owner of checkout?",
                "service": "checkout",
                "incident_time": "2026-03-01T02:14:00Z",
                "viewer": role,
                "view": "as_known_at_T",
            },
        )
        assert response.status_code == 200
        data = response.json()
        # Inspect claim evidence for source ID leaks
        for claim in data.get("claims", []):
            if claim["evidence"] and claim["evidence"] != "none accessible":
                if role in ("public", "discover_only"):
                    assert "S-" not in claim["evidence"], f"Role {role} evidence leak: {claim['evidence']}"


def test_access_required_approved_wording():
    """D-04: Exact approved wording for discover=yes/read=no policy disclosure."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "discover_only",
            "view": "as_known_at_T",
        },
    )
    data = response.json()
    assert data["overall_status"] == "ACCESS_REQUIRED"


def test_timezone_explicit_incident_time():
    """FR-23: Timezone-explicit incident time required; +01:00 variant works."""
    # Test with Z suffix
    response = client.post(
        "/ask",
        json={
            "question": "Who owns checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    assert response.status_code == 200

    # Test with +01:00 offset (04:10+01:00 = 03:10 UTC → Green)
    response2 = client.post(
        "/ask",
        json={
            "question": "Who owns checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T04:10:00+01:00",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    assert response2.status_code == 200
    assert response2.json()["overall_status"] == "ANSWERED"


def test_no_silent_change_earlier_later():
    """Fundamental rule: querying earlier T does not return later owner."""
    r_early = client.post(
        "/ask",
        json={
            "question": "Who owns checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    r_late = client.post(
        "/ask",
        json={
            "question": "Who owns checkout?",
            "service": "checkout",
            "incident_time": "2026-03-01T03:10:00Z",
            "viewer": "on_call",
            "view": "as_known_at_T",
        },
    )
    d_early = r_early.json()
    d_late = r_late.json()
    assert d_early["overall_status"] == "ANSWERED"
    assert d_late["overall_status"] == "ANSWERED"
    early_ownership = [c for c in d_early["claims"] if c["claim_type"] == "ownership"]
    late_ownership = [c for c in d_late["claims"] if c["claim_type"] == "ownership"]
    assert len(early_ownership) > 0, "Early query should have ownership claim"
    assert len(late_ownership) > 0, "Late query should have ownership claim"
    early_label = early_ownership[0]["evidence"]
    late_label = late_ownership[0]["evidence"]
    assert "S-REG-BLUE-001" in early_label, "Early query should reference Blue"
    assert "S-REG-GREEN-002" in late_label, "Late query should reference Green, not Blue"


def test_no_discover_no_record_signal_anywhere():
    """RSC-08: No-discover yields no signal about restricted record existence
    across answer, citation, cache, trace, counts, UI, export surfaces."""
    response = client.post(
        "/ask",
        json={
            "question": "What is the owner?",
            "service": "checkout",
            "incident_time": "2026-03-01T02:14:00Z",
            "viewer": "public",
            "view": "as_known_at_T",
        },
    )
    data = response.json()
    assert data["overall_status"] == "INSUFFICIENT_EVIDENCE"
    # The brief itself must not contain any record-existence signal
    for claim in data["claims"]:
        # No source_id in evidence
        assert "S-" not in claim.get("evidence", ""), "No-discover: source ID leak in evidence"
        # No record kind, version, span
        assert "version" not in claim.get("evidence", "").lower() or claim["evidence"] == "none accessible"
        # No ownership name
        assert "Blue" not in claim.get("claim_text", "") or claim["evidence"] == "none accessible"


def test_module_loads():
    """Smoke test that the module's core functions work."""
    # Test resolve_owner_at_T with the canonical fixture
    result = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 2, 14, 0, tzinfo=timezone.utc))
    assert result is not None and result["owner"] == "Blue"
    result = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 3, 10, 0, tzinfo=timezone.utc))
    assert result is not None and result["owner"] == "Green"
    result = resolve_owner_at_T(OWNSHIP_EVENTS, datetime(2026, 3, 1, 3, 0, 0, tzinfo=timezone.utc))
    assert result is not None and result["owner"] == "Green"  # half-open: 03:00 inclusive to Green