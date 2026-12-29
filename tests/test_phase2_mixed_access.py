from datetime import datetime, timezone

from fastapi.testclient import TestClient

from incident_desk.api import app
from incident_desk.db.ask import DBTask, _access_gate, _approval_claim, _current_contact_claim, _interpret_db_question, _needs_db_clarification
from incident_desk.domain import AskRequest, EvidenceRecord, Outcome, Span
from incident_desk.presentation import readable_utc_12h


def test_readable_incident_clock_distinguishes_midnight_and_noon() -> None:
    assert readable_utc_12h(datetime(2026, 3, 1, 0, 14, tzinfo=timezone.utc)).startswith("12:14 a.m. UTC")
    assert readable_utc_12h(datetime(2026, 3, 1, 12, 14, tzinfo=timezone.utc)).startswith("12:14 p.m. UTC")


def test_runbook_recommendation_is_routed_and_missing_service_is_clarified() -> None:
    question = "What does the checkout timeout runbook recommend?"
    req = AskRequest(question=question, service_id="checkout")
    tasks = _interpret_db_question(req)
    assert [task.name for task in tasks] == ["runbook_procedure"]
    assert _needs_db_clarification(req, tasks[0]) is None

    missing = AskRequest(question=question)
    clarification = _needs_db_clarification(missing, _interpret_db_question(missing)[0])
    assert clarification is not None
    assert clarification.status == Outcome.CLARIFICATION_NEEDED
    assert clarification.basis["missing"] == "service_id"
    assert [task.name for task in _interpret_db_question(AskRequest(
        question="Does the checkout timeout runbook approve rollback for INC-104?", service_id="checkout"
    ))] == ["runbook_authority"]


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


def test_revocation_display_names_only_the_cited_recorded_role() -> None:
    record = EvidenceRecord(
        source_id="APR-INC104-ROLLBACK-REV", version_id="v1", source_kind="approval_revocation",
        service_id="checkout", recorded_at=datetime(2026, 3, 1, 2, 55, tzinfo=timezone.utc),
        spans={"revocation": Span(
            "revocation", "INC-104 checkout rollback approval revoked by Incident Commander at 02:55 UTC",
            "json:$.text",
        )},
        metadata={"effective_access_rule": "internal_on_call", "rows": [{
            "incident_id": "INC-104", "action": "rollback", "signed": True,
            "signature_valid": True, "revoked": True, "approver_role": "Incident Commander",
            "effective_at_utc": "2026-03-01T02:55:00Z",
        }]},
    )
    req = AskRequest(
        question="May I roll back checkout for INC-104 at 03:10?", incident_id="INC-104",
        service_id="checkout", action_time="2026-03-01T03:10:00Z", demo_persona="on_call_engineer",
    )
    claim = _approval_claim(req, [record], DBTask("approval"))[0]
    assert claim.status == Outcome.ANSWERED
    assert claim.display_text == (
        "Incident Commander revoked the approval to roll back checkout for INC-104 "
        "at 2:55 a.m. UTC on 1 March 2026, so rollback was not authorized "
        "at 3:10 a.m. UTC on 1 March 2026."
    )
    assert [c.label() for c in claim.citations] == ["APR-INC104-ROLLBACK-REV@v1#revocation"]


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
