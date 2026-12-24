from datetime import datetime, timezone

from fastapi.testclient import TestClient

from incident_desk.api import app
from incident_desk.db.ask import _access_gate, _current_contact_claim
from incident_desk.domain import AskRequest, EvidenceRecord, Outcome, Span


def _source(source_id: str, rule: str) -> EvidenceRecord:
    return EvidenceRecord(
        source_id=source_id,
        version_id="v1",
        source_kind="ownership_registry",
        service_id="checkout",
        recorded_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
        metadata={"effective_access_rule": rule},
    )


def test_readable_owner_cannot_override_unreadable_authority() -> None:
    readable = _source("REG-BLUE", "internal_on_call")
    hidden = _source("REG-GREEN", "restricted_discover_read_security_only")
    gate, records = _access_gate(
        "on_call_engineer", [readable, hidden],
        claim_type="ownership_at_time", times={},
        generic_text="Ownership cannot be verified.",
    )
    assert records == []
    assert gate is not None
    assert gate.status == Outcome.ACCESS_REQUIRED
    assert gate.citations == []
    assert "REG-GREEN" not in gate.text
    assert "REG-GREEN" not in str(gate.basis)


def test_no_discover_does_not_reveal_even_a_mixed_authority_set() -> None:
    gate, records = _access_gate(
        "public", [_source("REG-BLUE", "internal_on_call"), _source("REG-GREEN", "restricted_discover_read_security_only")],
        claim_type="ownership_at_time", times={}, generic_text="Ownership cannot be verified.",
    )
    assert records == []
    assert gate is not None and gate.status == Outcome.INSUFFICIENT_EVIDENCE
    assert gate.citations == []
    assert "REG-" not in gate.text
    assert "REG-" not in str(gate.basis)


def test_hosted_mode_never_silently_uses_phase1_fixtures(monkeypatch) -> None:
    monkeypatch.delenv("INCIDENT_DESK_DATABASE_URL", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    response = TestClient(app).post("/ask", json={
        "question": "Who owned checkout at the incident time?",
        "service_id": "checkout",
        "event_time": "2026-03-01T02:14:00Z",
        "demo_persona": "on_call_engineer",
    })
    assert response.status_code == 503
    assert response.json()["outcome"] == "UNAVAILABLE"
    assert response.json()["claims"] == []


def test_overlapping_roster_contacts_require_review() -> None:
    records = []
    for team in ("Team Blue", "Team Green"):
        row = {
            "primary_contact": f"{team.split()[-1].lower()}@fictional.example",
            "owner_team": team,
            "recorded_at_utc": "2026-03-01T03:00:00Z",
            "effective_from_utc": "2026-03-01T03:00:00Z",
            "effective_to_utc": None,
        }
        records.append(EvidenceRecord(
            source_id=f"ROSTER-{team.split()[-1].upper()}", version_id="v1", source_kind="roster",
            service_id="checkout", recorded_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
            spans={"contact_row": Span("contact_row", f"{team} {row['primary_contact']}", "row:1")},
            metadata={"effective_access_rule": "internal_on_call", "rows": [row]},
        ))
    req = AskRequest(question="Who should I page for checkout?", service_id="checkout", demo_persona="on_call_engineer")
    claims = _current_contact_claim(req, records, "2026-03-01T03:10:00Z")
    assert len(claims) == 1
    assert claims[0].status == Outcome.NEEDS_REVIEW
    assert len(claims[0].citations) == 2
