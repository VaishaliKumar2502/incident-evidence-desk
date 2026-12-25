from __future__ import annotations

from fastapi.testclient import TestClient

from incident_desk.api import app

client = TestClient(app)


def ask(payload):
    return client.post("/ask", json=payload)


def test_supported_answers_have_short_readable_utc_display_text():
    ownership = ask({
        "question": "Who owned checkout at the incident time?",
        "service_id": "checkout",
        "event_time": "2026-03-01T02:14:00Z",
        "demo_persona": "on_call_engineer",
    }).json()["claims"][0]
    assert ownership["text"].startswith("checkout owner at 2026-03-01T02:14:00Z")
    assert ownership["display_text"] == (
        "The checkout service was owned by Team Blue at 1 March 2026, 02:14 UTC."
    )

    alerts = ask({
        "question": "What alerts fired for checkout?",
        "service_id": "checkout",
        "event_time": "2026-03-01T02:14:00Z",
        "demo_persona": "on_call_engineer",
    }).json()["claims"][0]
    assert alerts["display_text"].startswith(
        "The checkout service showed observed alert evidence near 1 March 2026, 02:14 UTC:"
    )
    assert "1 March 2026, 02:20 UTC" in alerts["display_text"]
    assert "2026-03-01T" not in alerts["display_text"]

    runbook = ask({
        "question": "What does the checkout timeout runbook recommend?",
        "service_id": "checkout",
        "demo_persona": "on_call_engineer",
    }).json()["claims"][0]
    assert "Checkout Timeout Runbook" in runbook["display_text"]
    assert "checkout service" in runbook["display_text"]
    assert "15 February 2026, 10:00 UTC" in runbook["display_text"]
    assert "does not grant approval" in runbook["display_text"]

    revoked = ask({
        "question": "Am I authorized to roll back checkout?",
        "incident_id": "INC-104",
        "service_id": "checkout",
        "action_time": "2026-03-01T03:10:00Z",
        "demo_persona": "on_call_engineer",
    }).json()["claims"][0]
    assert revoked["display_text"].startswith(
        "Rollback for the checkout service on INC-104 is not authorized at 1 March 2026, 03:10 UTC"
    )

    authorized = ask({
        "question": "Am I authorized to roll back checkout?",
        "incident_id": "INC-104",
        "service_id": "checkout",
        "action_time": "2026-03-01T02:50:00Z",
        "demo_persona": "on_call_engineer",
    }).json()["claims"][0]
    assert authorized["display_text"].startswith(
        "Rollback for the checkout service on INC-104 is authorized at 1 March 2026, 02:50 UTC"
    )


def test_ui_uses_answer_sentence_and_honest_dashboard_empty_state():
    page = client.get("/").text
    assert "c.display_text || c.text" in page
    assert "No requests recorded for this persona since process start." in page
    assert "answer.className = 'answer-paragraph'" in page
    assert "part.appendChild(btn)" in page
    assert "btn.addEventListener('click', () => showCitation(label, cit))" in page
    assert "addEventListener('change'" in page
    assert "resetAnswer(" in page
    assert "clearCitation(" in page
    assert "REG-CHECKOUT" not in page
    assert "Team Blue" not in page
    assert '<option value="security_reviewer">Security reviewer</option>' in page
    assert "simulated; not a login" in page
    assert 'id="question"' in page and 'id="conversationList"' in page
    assert 'id="service_id"' not in page and 'id="event_time"' not in page
    assert 'id="incident_id"' not in page and 'id="action_time"' not in page
    assert 'id="time_view"' not in page
    assert "conversation_id: activeConversationId" in page
    assert "X-Demo-Session" in page
    assert "sessionToken()" in page
    assert "reopenConversation(" in page
    assert "renderStoredMessages(" in page
    assert "completeness-note" in page
    assert 'id="chatBody" class="chat-body"' in page
    assert 'id="evidenceDialog" class="evidence-dialog"' in page
    assert "generationAtSend !== generation" in page
    assert "activeRequest.abort()" in page
    assert "event.key === 'Enter' && !event.shiftKey" in page


def test_restricted_persona_cannot_inspect_hidden_evidence_in_response_or_ui():
    on_call = ask({
        "question": "Who owned checkout at 02:14?",
        "service_id": "checkout",
        "event_time": "2026-03-01T02:14:00Z",
        "demo_persona": "on_call_engineer",
    }).json()["claims"][0]
    assert on_call["citations"][0]["span_text"].startswith("checkout owner=Team Blue")

    discover = ask({
        "question": "Who owned checkout at 02:14?",
        "service_id": "checkout",
        "event_time": "2026-03-01T02:14:00Z",
        "demo_persona": "discover_only_engineer",
    }).json()
    discover_claim = discover["claims"][0]
    assert discover_claim["citations"] == []
    assert discover_claim["display_text"] == discover_claim["text"]
    discover_dump = str(discover).lower()
    for hidden in ("span_text", "team blue", "reg-checkout", "owner_row"):
        assert hidden not in discover_dump

    public = ask({
        "question": "Who owned checkout at 02:14?",
        "service_id": "checkout",
        "event_time": "2026-03-01T02:14:00Z",
        "demo_persona": "public",
    }).json()
    public_claim = public["claims"][0]
    assert public_claim["citations"] == []
    assert public_claim["display_text"] == public_claim["text"]
    public_dump = str(public).lower()
    for hidden in ("span_text", "team blue", "team green", "reg-checkout", "owner_row"):
        assert hidden not in public_dump

    page = client.get("/").text
    assert "for (const cit of citations)" in page
    assert "span.textContent = cit.span_text" in page
    assert "fetch('/fixtures" not in page


def test_question_only_unsupported_boundary_and_hosted_fail_closed(monkeypatch):
    unsupported = ask({"question": "What is your name?"}).json()
    assert unsupported["outcome"] == "UNSUPPORTED_REQUEST"
    assert "who owned checkout" in unsupported["claims"][0]["display_text"].lower()
    assert unsupported["claims"][0]["citations"] == []

    monkeypatch.setenv("INCIDENT_DESK_EVIDENCE_MODE", "postgres")
    unavailable = ask({"question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026?"})
    assert unavailable.status_code == 503
    assert unavailable.json()["claims"] == []


def test_question_only_two_time_views_do_not_conflate_event_and_knowledge_time():
    response = ask({
        "question": "Who owned checkout at 2:14 a.m. UTC on 1 March 2026 as known at 3:00 a.m. UTC on 1 March 2026?"
    })
    assert response.status_code == 200
    payload = response.json()
    assert payload["basis"]["time_view"] == "as_known_at_T"
    assert payload["basis"]["as_known_at"] == "2026-03-01T03:00:00Z"
    assert payload["claims"][0]["relevant_times"]["event_time"] == "2026-03-01T02:14:00Z"

    ambiguous = ask({"question": "Who owned checkout as known at 3:00 a.m. UTC on 1 March 2026?"}).json()
    assert ambiguous["outcome"] == "CLARIFICATION_NEEDED"
    assert ambiguous["unresolved"][0]["missing"] == "event_time"
