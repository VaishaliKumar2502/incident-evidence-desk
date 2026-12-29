from __future__ import annotations

import logging

from fastapi.testclient import TestClient

import incident_desk.api as api
from incident_desk.api import app
from incident_desk.fixtures import ALL_RECORDS
from incident_desk.telemetry import telemetry

client = TestClient(app)


def setup_function(_):
    telemetry.reset_for_tests()
    api._source_lookup = None


def teardown_function(_):
    api._source_lookup = None


def test_success_updates_metrics_once_and_has_stages():
    before = client.get('/metrics', params={'persona': 'on_call_engineer'}).json()
    r = client.post('/ask', json={"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    assert r.status_code == 200
    body = r.json()
    assert body['request_id']
    assert body['diagnostics']['stages']
    after = client.get('/metrics', params={'persona': 'on_call_engineer'}).json()
    assert after['requests_total'] == before['requests_total'] + 1
    assert after['outcome_counts'].get('ANSWERED', 0) == before['outcome_counts'].get('ANSWERED', 0) + 1
    assert after['duration_ms']['count'] == before['duration_ms']['count'] + 1
    assert any(e['request_id'] == body['request_id'] for e in after['recent_events'])
    stages = [s['stage'] for s in body['diagnostics']['stages']]
    assert {'interpret', 'access', 'fetch', 'authority_time', 'build'} <= set(stages)


def test_e2_on_call_restricted_request_then_public_dashboard_no_leak():
    # on-call makes restricted requests (ownership, approval revocation)
    r1 = client.post('/ask', json={"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    r2 = client.post('/ask', json={"question": "Am I authorized to roll back checkout?", "incident_id": "INC-104", "service_id": "checkout", "action_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer"})
    assert r1.status_code == 200 and r2.status_code == 200
    oncall = client.get('/metrics', params={'persona': 'on_call_engineer'}).json()
    assert oncall['requests_total'] == 2

    # public + discover-only dashboard reads must show zero signal of those restricted requests
    for persona in ('public', 'discover_only_engineer'):
        pub = client.get('/metrics', params={'persona': persona}).json()
        assert pub['requests_total'] == 0
        assert pub['outcome_counts'] == {}
        assert pub['error_counts'] == {}
        assert pub['duration_ms']['count'] == 0
        assert pub['recent_events'] == []
        dumped = str(pub).lower()
        assert 'reg-checkout' not in dumped
        assert 'apr-inc104' not in dumped
        assert 'blue' not in dumped
        assert 'rollback' not in dumped
        assert 'ownership' not in dumped
        assert r1.json()['request_id'] not in dumped
        assert r2.json()['request_id'] not in dumped


def test_e3_api_503_via_controlled_seam_exactly_one_metric_event_and_correlation(caplog):
    def boom(_service_id):
        raise RuntimeError('controlled required-source failure')

    api._source_lookup = boom
    before = telemetry.snapshot(persona='on_call_engineer')
    with caplog.at_level(logging.INFO, logger='incident_desk.structured'):
        r = client.post('/ask', json={"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    assert r.status_code == 503
    body = r.json()
    assert body['outcome'] == 'UNAVAILABLE'
    assert body['claims'] == []
    rid = body['request_id']
    after = telemetry.snapshot(persona='on_call_engineer')
    assert after['requests_total'] == before['requests_total'] + 1
    assert after['outcome_counts'].get('UNAVAILABLE', 0) == before['outcome_counts'].get('UNAVAILABLE', 0) + 1
    assert after['error_counts'].get('dependency', 0) == before['error_counts'].get('dependency', 0) + 1
    events = [e for e in after['recent_events'] if e['request_id'] == rid]
    assert len(events) == 1
    assert events[0]['http_status'] == 503
    assert any(s.get('stage') == 'fetch' and s.get('status') == 'error' for s in events[0]['stages'])
    assert body['diagnostics']['request_id'] == rid
    logs = [rec.getMessage() for rec in caplog.records if rec.name == 'incident_desk.structured' and rid in rec.getMessage()]
    assert len(logs) == 1
    assert '"http_status": 503' in logs[0] or '"http_status":503' in logs[0]


def test_citation_exact_span_text_returned_and_hidden_from_no_discover():
    r = client.post('/ask', json={"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    cit = r.json()['claims'][0]['citations'][0]
    assert 'checkout owner=Team Blue' in cit['span_text']
    assert cit['locator'] == 'row:checkout:team-blue:v1'
    pub = client.post('/ask', json={"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "public"})
    assert pub.json()['claims'][0]['citations'] == []
    assert 'span_text' not in str(pub.json())


def test_untrusted_markup_in_passage_preserved_and_not_in_inline_js(monkeypatch):
    # Citation text containing punctuation/markup must be exact and rendered via DOM textContent.
    from incident_desk.domain import Span
    untrusted = '<script>alert("x")</script> & "quotes" \'single\' <b>tag</b>'
    patched = [type(r)(**{**r.__dict__, 'spans': {**r.spans, 'owner_row': Span('owner_row', untrusted, r.spans['owner_row'].locator)}})
               if r.source_id == 'REG-CHECKOUT' and r.version_id == 'v1' else r for r in ALL_RECORDS]
    monkeypatch.setattr('incident_desk.fixtures.ALL_RECORDS', patched)
    r = client.post('/ask', json={"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    cit = r.json()['claims'][0]['citations'][0]
    assert cit['span_text'] == untrusted
    page = client.get('/').text
    assert 'showCitation(' in page and 'addEventListener' in page
    assert 'span.textContent = cit.span_text' in page
    assert 'onclick="showCitation' not in page
    assert 'JSON.stringify(cit)' not in page
    assert '<script>alert' not in page


def test_demo_page_and_dashboard_served_and_fresh_request_changes_diagnostics():
    p = client.get('/')
    assert p.status_code == 200 and 'id="askBtn" type="button">Send</button>' in p.text
    d = client.get('/dashboard')
    assert d.status_code == 200
    r1 = client.post('/ask', json={"question": "Who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "on_call_engineer"})
    r2 = client.post('/ask', json={"question": "Am I authorized to roll back checkout?", "incident_id": "INC-104", "service_id": "checkout", "action_time": "2026-03-01T03:10:00Z", "demo_persona": "on_call_engineer"})
    assert r1.json()['request_id'] != r2.json()['request_id']
    assert r1.json()['basis']['question_kind'] != r2.json()['basis']['question_kind']
    assert r1.json()['diagnostics']['stages'][0]['stage'] == 'interpret'
    assert r2.json()['diagnostics']['stages'][0]['stage'] == 'interpret'
    metrics = client.get('/metrics', params={'persona': 'on_call_engineer'}).json()
    assert metrics['requests_total'] >= 2
    assert metrics['since_process_start'] is True


def test_structured_logs_have_no_raw_question_and_correlate_by_request_id(caplog):
    with caplog.at_level(logging.INFO, logger='incident_desk.structured'):
        r = client.post('/ask', json={"question": "SUPER_SECRET_QUESTION_XYZ who owned checkout at 02:14?", "service_id": "checkout", "event_time": "2026-03-01T02:14:00Z", "demo_persona": "public"})
    lines = [rec.getMessage() for rec in caplog.records if rec.name == 'incident_desk.structured']
    assert lines
    assert any(r.json()['request_id'] in ln for ln in lines)
    assert all('SUPER_SECRET_QUESTION_XYZ' not in ln for ln in lines)
    assert all('REG-CHECKOUT' not in ln for ln in lines)
