from __future__ import annotations

import json
import logging
from time import perf_counter
from typing import Any, Optional

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .access import normalize_persona
from .domain import AskRequest, Outcome, parse_utc
from .router import handle_request
from .telemetry import new_request_id, telemetry

app = FastAPI(title="Incident Evidence Desk (Phase 1 slice)", version="0.1.0")

# Internal controlled dependency seams for failure/quota injection (tests only; not public parameters).
_source_lookup = None
_inference_seam = None


class QuotaExhaustedError(RuntimeError):
    status_code = 429

logger = logging.getLogger("incident_desk.structured")
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def _log_event(request_id, outcome, http_status, duration_ms, stages, persona):
    # Structured log: no raw question, no secrets, no hidden source details for no_discover.
    role = normalize_persona(persona)
    safe_stages = [
        {"stage": st.get("stage"), "status": st.get("status")}
        for st in (stages or [])
    ]
    if role == "no_discover":
        safe_stages = [{"stage": st["stage"], "status": st["status"]} for st in safe_stages]
    logger.info(json.dumps({
        "ts": "structured", "request_id": request_id, "outcome": outcome,
        "http_status": http_status, "duration_ms": duration_ms,
        "stages": safe_stages, "persona": role,
    }, sort_keys=True))


class AskBody(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    incident_id: Optional[str] = Field(default=None, max_length=64)
    service_id: Optional[str] = Field(default=None, max_length=64)
    service: Optional[str] = Field(default=None, max_length=64)  # alias
    incident_time: Optional[str] = Field(default=None, max_length=64)
    event_time: Optional[str] = Field(default=None, max_length=64)  # alias
    action_time: Optional[str] = Field(default=None, max_length=64)
    action: Optional[str] = Field(default=None, max_length=64)
    proposed_action: Optional[str] = Field(default=None, max_length=64)
    time_view: Optional[str] = Field(default=None, max_length=64)
    demo_persona: Optional[str] = Field(default=None, max_length=64)
    viewer: Optional[str] = Field(default=None, max_length=64)  # simulated alias

    model_config = {"extra": "forbid"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
def metrics(persona: str = "on_call_engineer") -> dict[str, Any]:
    # Metrics/diagnostics follow same visibility policy as answer surface.
    return telemetry.snapshot(persona=persona)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> str:
    return DASHBOARD_HTML


@app.get("/", response_class=HTMLResponse)
def demo_page() -> str:
    return DEMO_HTML


@app.post("/ask")
def ask(body: AskBody) -> JSONResponse:
    request_id = new_request_id()
    started = perf_counter()
    trace: list[dict[str, Any]] = []
    service_id = body.service_id or body.service
    event_time = body.event_time or body.incident_time
    demo_persona = body.demo_persona or body.viewer or "on_call_engineer"
    action = body.action or body.proposed_action

    for name, val in [("event_time", event_time), ("action_time", body.action_time)]:
        if val is not None:
            try:
                parse_utc(val)
            except Exception as e:
                duration_ms = int((perf_counter() - started) * 1000)
                _log_event(request_id, "INVALID_INPUT", 422, duration_ms, [], demo_persona)
                telemetry.record({
                    "request_id": request_id, "outcome": "INVALID_INPUT", "http_status": 422,
                    "persona": demo_persona,
                    "duration_ms": duration_ms, "question_kind": ["validation"],
                    "stages": [{"stage":"validate","status":"error","duration_ms":duration_ms,"detail":{"field":name}}]
                })
                return JSONResponse(status_code=422, content={"error": "invalid_timestamp", "field": name, "detail": str(e), "request_id": request_id})

    req = AskRequest(
        question=body.question,
        incident_id=body.incident_id,
        service_id=service_id,
        event_time=event_time,
        action_time=body.action_time,
        time_view=body.time_view,
        demo_persona=demo_persona,
        action=action,
    )
    if _inference_seam is not None:
        try:
            _inference_seam(body.question)
        except QuotaExhaustedError:
            trace.append({"stage": "optional_inference", "status": "error", "duration_ms": 0, "detail": {"upstream_status": 429}})
            duration_ms = int((perf_counter() - started) * 1000)
            _log_event(request_id, "UNAVAILABLE", 503, duration_ms, trace, demo_persona)
            telemetry.record({
                "request_id": request_id, "outcome": "UNAVAILABLE", "http_status": 503,
                "persona": demo_persona, "duration_ms": duration_ms,
                "question_kind": ["optional_inference"], "error_category": "quota_exhausted",
                "stages": trace,
            })
            return JSONResponse(status_code=503, content={
                "outcome": "UNAVAILABLE", "complete": False, "claims": [],
                "unresolved": [{"task": "optional_inference", "status": "UNAVAILABLE", "reason": "HTTP 429 quota exhausted"}],
                "basis": {"error": "quota_exhausted", "upstream_status": 429},
                "safe_next_step": "Optional no-charge inference quota exhausted (HTTP 429). Deterministic evidence-only mode remains available; no paid fallback or silent replay.",
                "request_id": request_id, "diagnostics": {"request_id": request_id, "stages": trace}
            })

    try:
        resp = handle_request(req, trace=trace, source_lookup=_source_lookup)
    except LookupError:
        duration_ms = int((perf_counter() - started) * 1000)
        _log_event(request_id, "UNAVAILABLE", 503, duration_ms, trace, demo_persona)
        telemetry.record({
            "request_id": request_id, "outcome": "UNAVAILABLE", "http_status": 503,
            "persona": demo_persona,
            "duration_ms": duration_ms, "question_kind": ["dependency"], "error_category": "dependency",
            "stages": trace + [{"stage":"build","status":"error","duration_ms":0,"detail":{"error":"unavailable"}}],
        })
        return JSONResponse(status_code=503, content={
            "outcome": "UNAVAILABLE", "complete": False, "claims": [],
            "unresolved": [{"task": "dependency", "status": "UNAVAILABLE", "reason": "required dependency unavailable"}],
            "basis": {"error": "unavailable"}, "safe_next_step": "Retry when required evidence sources are available; do not fabricate an answer.",
            "request_id": request_id, "diagnostics": {"request_id": request_id, "stages": trace}
        })

    status = 503 if resp.outcome == Outcome.UNAVAILABLE else 200
    duration_ms = int((perf_counter() - started) * 1000)
    payload = resp.to_dict()
    # Resolve exact permitted span text for each citation (clickable evidence in demo).
    from .fixtures import ALL_RECORDS
    from .access import access_decision
    index = {(r.source_id, r.version_id): r for r in ALL_RECORDS}
    for c in payload["claims"]:
        for cit in c.get("citations", []):
            rec = index.get((cit["source_id"], cit["version_id"]))
            if rec and rec.spans.get(cit["span_id"]) and access_decision(demo_persona, rec).can_read:
                cit["span_text"] = rec.spans[cit["span_id"]].text
                cit["locator"] = rec.spans[cit["span_id"]].locator
    payload["request_id"] = request_id
    # Diagnostics are access-filtered by telemetry snapshot logic for dashboard; inline diagnostics
    # include only synthetic permitted details and never raw question.
    payload["diagnostics"] = {
        "request_id": request_id,
        "duration_ms": duration_ms,
        "stages": trace,
        "visibility_note": "Diagnostics are synthetic/access-filtered; raw question text is not logged.",
    }
    # For no_discover, redact stage details in response diagnostics too.
    if normalize_persona(demo_persona) == "no_discover":
        payload["diagnostics"]["stages"] = [{"stage": s["stage"], "status": s["status"], "duration_ms": s.get("duration_ms",0), "detail": {"redacted": "hidden_by_policy"}} for s in trace]
        payload["diagnostics"]["access"] = "no_discover_redacted"

    _log_event(request_id, resp.outcome.value, status, duration_ms, trace, demo_persona)
    telemetry.record({
        "request_id": request_id,
        "persona": demo_persona,
        "outcome": resp.outcome.value,
        "http_status": status,
        "duration_ms": duration_ms,
        "question_kind": payload.get("basis", {}).get("question_kind", []),
        "error_category": ("dependency" if resp.outcome == Outcome.UNAVAILABLE else "server_error") if status >= 500 else None,
        "stages": trace,
    })
    return JSONResponse(status_code=status, content=payload)


DEMO_HTML = r"""<!doctype html>
<html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Incident Evidence Desk - Phase 1 Demo</title>
<style>
body{font-family:system-ui,Arial,sans-serif;margin:20px;line-height:1.35;background:#fafafa;color:#111}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:14px}
label{display:block;font-size:12px;margin-top:8px;color:#333}
input,select,textarea{width:100%;padding:8px;margin-top:4px;border:1px solid #bbb;border-radius:6px;box-sizing:border-box}
textarea{min-height:72px}
button{margin-top:10px;padding:10px 14px;border:0;border-radius:6px;background:#1f5eff;color:#fff;cursor:pointer}
small{color:#555}
pre{white-space:pre-wrap;word-break:break-word;background:#f6f6f6;padding:10px;border-radius:6px}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;background:#eee;font-size:12px;margin-right:6px}
.kv{font-size:13px}
ul{padding-left:18px}
.warn{color:#8a4b00}
</style></head><body>
<h2>Incident Evidence Desk (Phase 1 demo)</h2>
<p><small>Read-only evidence assistant. <b>Demo persona is simulated</b> (not authentication). Incident context is user-supplied/selected and not authenticated. No action execution endpoint.</small></p>
<div class="grid">
  <div class="card">
    <h3>Ask</h3>
    <label>Question (free text)</label>
    <textarea id="question">Who owned checkout at the incident time?</textarea>
    <label>Service (optional, visible)</label>
    <input id="service_id" value="checkout" />
    <label>Incident/event time (optional, timezone-explicit ISO-8601)</label>
    <input id="event_time" value="2026-03-01T02:14:00Z" />
    <label>Incident ID (optional)</label>
    <input id="incident_id" value="INC-104" />
    <label>Action time (optional, for approval checks)</label>
    <input id="action_time" value="2026-03-01T03:10:00Z" />
    <label>Time view</label>
    <select id="time_view"><option value="latest_available">latest_available (default)</option><option value="as_known_at_T">as_known_at_T</option></select>
    <label>Demo persona (simulated, not auth)</label>
    <select id="demo_persona"><option value="on_call_engineer">on_call_engineer</option><option value="discover_only_engineer">discover_only_engineer</option><option value="public">public/no_discover</option></select>
    <button id="askBtn" onclick="ask()">Send fresh /ask request</button>
    <p class="kv"><span class="pill">Current snapshot/time view: <span id="snapshotLabel">latest_available_authoritative_snapshot</span></span></p>
    <p class="kv">Request ID: <code id="requestId">-</code></p>
    <p class="kv warn">Raw question text is not logged by telemetry; diagnostics are access-filtered.</p>
  </div>
  <div class="card">
    <h3>Answer</h3>
    <div id="outcome" class="pill">no request yet</div>
    <div id="claims"></div>
    <h4>How this answer was reached</h4>
    <div id="citation-detail" class="card" style="display:none;background:#f3f8ff;margin-bottom:8px"></div>
    <pre id="diagnostics">No diagnostics yet.</pre>
  </div>
</div>
<div class="card" style="margin-top:16px">
  <h3>Integrated dashboard (in-memory, since process start)</h3>
  <p><small>Bounded local telemetry only. Not persistent, not cross-worker. Shows counts/outcomes/durations and recent access-filtered events.</small></p>
  <button onclick="loadMetrics()">Refresh dashboard</button>
  <pre id="metrics">Loading...</pre>
</div>
<script>
async function ask(){
  const body = {
    question: document.getElementById('question').value,
    service_id: document.getElementById('service_id').value || null,
    event_time: document.getElementById('event_time').value || null,
    incident_id: document.getElementById('incident_id').value || null,
    action_time: document.getElementById('action_time').value || null,
    time_view: document.getElementById('time_view').value || null,
    demo_persona: document.getElementById('demo_persona').value || null
  };
  const r = await fetch('/ask', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  const data = await r.json();
  render(data, r.status);
  await loadMetrics();
}
function render(data, status){
  document.getElementById('outcome').textContent = (data.outcome || 'ERROR') + ' (HTTP ' + status + ')';
  document.getElementById('requestId').textContent = data.request_id || '-';
  const snap = (data.basis && (data.basis.as_known_at || data.basis.snapshot_at)) || 'n/a';
  document.getElementById('snapshotLabel').textContent = (data.basis && data.basis.time_view ? data.basis.time_view + ' / ' : '') + snap;
  const claims = data.claims || [];
  const claimsRoot = document.getElementById('claims');
  claimsRoot.replaceChildren();
  for (const c of claims){
    const ul = document.createElement('ul');
    for (const cit of (c.citations||[])){
      const label = `${cit.source_id}@${cit.version_id}#${cit.span_id}`;
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'citation-btn';
      btn.style.cssText = 'background:#eee;color:#111;padding:4px 8px';
      btn.textContent = label;  // citation text never embedded in inline JS/HTML
      btn.addEventListener('click', () => showCitation(label, cit));
      li.appendChild(btn);
      ul.appendChild(li);
    }
    if (!(c.citations||[]).length){
      const li = document.createElement('li');
      const em = document.createElement('em');
      em.textContent = 'No visible citations';
      li.appendChild(em);
      ul.appendChild(li);
    }
    const wrap = document.createElement('div');
    wrap.style.cssText = 'border-top:1px solid #eee;padding-top:8px;margin-top:8px';
    const head = document.createElement('div');
    const tPill = document.createElement('span'); tPill.className='pill'; tPill.textContent = c.claim_type;
    const sPill = document.createElement('span'); sPill.className='pill'; sPill.textContent = c.status;
    head.appendChild(tPill); head.appendChild(sPill);
    const txt = document.createElement('div'); txt.textContent = c.text;
    const nxt = document.createElement('div'); nxt.className='kv';
    const nb = document.createElement('b'); nb.textContent = 'Safe next step context: ';
    nxt.appendChild(nb); nxt.appendChild(document.createTextNode(data.safe_next_step || ''));
    const cap = document.createElement('div'); cap.className='kv';
    const cb = document.createElement('b'); cb.textContent = 'Citations (exact, permitted):';
    cap.appendChild(cb);
    wrap.appendChild(head); wrap.appendChild(txt); wrap.appendChild(nxt); wrap.appendChild(cap); wrap.appendChild(ul);
    claimsRoot.appendChild(wrap);
  }
  if ((data.unresolved||[]).length){
    const h = document.createElement('h4'); h.textContent = 'Unresolved / needs clarification';
    const pre = document.createElement('pre'); pre.textContent = JSON.stringify(data.unresolved, null, 2);
    claimsRoot.appendChild(h); claimsRoot.appendChild(pre);
  }
  document.getElementById('diagnostics').textContent = JSON.stringify({request_id:data.request_id, basis:data.basis, diagnostics:data.diagnostics, safe_next_step:data.safe_next_step}, null, 2);
}
function showCitation(label, cit){
  const box = document.getElementById('citation-detail');
  box.replaceChildren();
  box.style.display = 'block';
  const b = document.createElement('b'); b.textContent = label;
  const sep = document.createElement('span'); sep.textContent = ' — ';
  const span = document.createElement('span'); span.className='span-text';
  span.textContent = cit.span_text || 'No permitted text';  // safe DOM text rendering
  box.appendChild(b); box.appendChild(sep); box.appendChild(span);
  if (cit.locator){
    const loc = document.createElement('div');
    const small = document.createElement('small'); small.textContent = 'locator: ' + cit.locator;
    loc.appendChild(small); box.appendChild(loc);
  }
}
async function loadMetrics(){
  const persona = document.getElementById('demo_persona').value;
  const r = await fetch('/metrics?persona=' + encodeURIComponent(persona));
  document.getElementById('metrics').textContent = JSON.stringify(await r.json(), null, 2);
}
loadMetrics();
</script></body></html>"""

DASHBOARD_HTML = """<!doctype html><html><head><meta charset='utf-8'><title>Dashboard</title></head>
<body><p>Dashboard is integrated into <a href='/'>/</a> (same visibility policy).</p></body></html>"""
