from incident_desk.question_context import infer_context


def test_single_question_extracts_distinct_event_and_action_times():
    found = infer_context(
        "What failed at checkout at 2:14 a.m. UTC, who owned it, and may I roll back INC-104 "
        "at 3:10 a.m. UTC on 1 March 2026?"
    )
    assert found == {
        "service_id": "checkout", "incident_id": "INC-104",
        "event_time": "2026-03-01T02:14:00Z", "action_time": "2026-03-01T03:10:00Z",
    }


def test_missing_date_or_ambiguous_service_is_not_guessed():
    assert "event_time" not in infer_context("Who owned checkout at 02:14?")
    assert "service_id" not in infer_context("Was checkout or payments responsible?", {"service_id": "checkout"})
    assert "incident_id" not in infer_context("Check INC-104 and INC-200", {"incident_id": "INC-104"})


def test_followup_fills_only_requested_missing_time_and_keeps_original_intent():
    original = "What failed at checkout at 2:14 a.m. UTC on 1 March 2026, who owned it, and may I roll back INC-104?"
    found = infer_context("At 3:10 a.m. UTC on 1 March 2026", pending_question=original, pending_missing="action_time")
    assert found["event_time"] == "2026-03-01T02:14:00Z"
    assert found["action_time"] == "2026-03-01T03:10:00Z"
    assert found["service_id"] == "checkout"


def test_reference_carries_service_but_not_prior_action_time():
    found = infer_context("Who owned it at 2:14 a.m. UTC on 1 March 2026?", {"service_id": "checkout", "incident_id": "INC-104", "action_time": "2026-03-01T03:10:00Z"})
    assert found["service_id"] == "checkout"
    assert found["event_time"] == "2026-03-01T02:14:00Z"
    assert "action_time" not in found


def test_invalid_or_conflicting_dates_do_not_invent_time():
    assert "event_time" not in infer_context("Who owned checkout at 3:10 UTC on 1 March 2026 or 2 March 2026?")
    assert "event_time" not in infer_context("Who owned checkout at 25:10 UTC on 1 March 2026?")
