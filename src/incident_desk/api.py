from __future__ import annotations

import json
import logging
import os
from time import perf_counter
from typing import Any, Optional

import psycopg
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .access import normalize_persona
from .db.ask import RevisionUnavailableError, db_access_decision, db_normalize_persona, handle_db_request as handle_db_ask
from .db.postgres import connect as db_connect
from .domain import AskRequest, Outcome, parse_utc
from .question_context import infer_context
from .router import handle_request
from .telemetry import new_request_id, telemetry

app = FastAPI(title="Incident Evidence Desk", version="0.2.0")

# Internal controlled dependency seams for failure/quota injection (tests only; not public parameters).
_source_lookup = None
_inference_seam = None


def _db_url() -> str | None:
    url = os.environ.get("INCIDENT_DESK_DATABASE_URL") or None
    if not url and (os.environ.get("VERCEL") or os.environ.get("INCIDENT_DESK_EVIDENCE_MODE") == "postgres"):
        raise RevisionUnavailableError("published PostgreSQL evidence is not configured")
    return url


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
    role = db_normalize_persona(persona) if os.environ.get("INCIDENT_DESK_DATABASE_URL") else normalize_persona(persona)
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
    as_known_at_utc: Optional[str] = Field(default=None, max_length=64)
    time_view: Optional[str] = Field(default=None, max_length=64)
    demo_persona: Optional[str] = Field(default=None, max_length=64)
    viewer: Optional[str] = Field(default=None, max_length=64)  # simulated alias
    conversation_context: Optional[dict[str, str]] = None  # synthetic browser-only context
    pending_question: Optional[str] = Field(default=None, max_length=500)
    pending_missing: Optional[str] = Field(default=None, max_length=64)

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
    inferred = infer_context(body.question, body.conversation_context,
                             pending_question=body.pending_question, pending_missing=body.pending_missing)
    service_id = body.service_id or body.service or inferred.get("service_id")
    event_time = body.event_time or body.incident_time or inferred.get("event_time")
    action_time = body.action_time or inferred.get("action_time")
    incident_id = body.incident_id or inferred.get("incident_id")
    as_known_at_utc = body.as_known_at_utc or inferred.get("as_known_at_utc")
    demo_persona = body.demo_persona or body.viewer or "on_call_engineer"
    action = body.action or body.proposed_action

    for name, val in [("event_time", event_time), ("action_time", action_time), ("as_known_at_utc", as_known_at_utc)]:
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
        question=body.pending_question or body.question,
        incident_id=incident_id,
        service_id=service_id,
        event_time=event_time,
        action_time=action_time,
        time_view=body.time_view or ("as_known_at_T" if as_known_at_utc else None),
        demo_persona=demo_persona,
        action=action,
        as_known_at_utc=as_known_at_utc,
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

    db_url = None
    try:
        db_url = _db_url()
        if db_url:
            with db_connect(db_url) as conn:
                # Pin the revision, policy events, typed facts, and citation spans
                # to one database snapshot for the entire answer.
                with conn.transaction():
                    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    resp = handle_db_ask(req, conn=conn, trace=trace)
        else:
            resp = handle_request(req, trace=trace, source_lookup=_source_lookup)
    except (LookupError, RevisionUnavailableError, psycopg.Error):
        duration_ms = int((perf_counter() - started) * 1000)
        _log_event(request_id, "UNAVAILABLE", 503, duration_ms, trace, demo_persona)
        telemetry.record({
            "request_id": request_id, "outcome": "UNAVAILABLE", "http_status": 503,
            "persona": demo_persona,
            "duration_ms": duration_ms, "question_kind": ["dependency"], "error_category": "dependency",
            "stages": trace + [{"stage": "fetch" if db_url else "build", "status": "error", "duration_ms": 0, "detail": {"error": "unavailable"}}],
        })
        return JSONResponse(status_code=503, content={
            "outcome": "UNAVAILABLE", "complete": False, "claims": [],
            "unresolved": [{"task": "dependency", "status": "UNAVAILABLE", "reason": "required evidence source unavailable"}],
            "basis": {"error": "unavailable"}, "safe_next_step": "Retry when required evidence sources are available; do not fabricate an answer.",
            "request_id": request_id, "diagnostics": {"request_id": request_id, "stages": trace}
        })

    status = 503 if resp.outcome == Outcome.UNAVAILABLE else 200
    duration_ms = int((perf_counter() - started) * 1000)
    payload = resp.to_dict()
    payload["conversation_context"] = {
        key: value for key, value in (("service_id", service_id), ("incident_id", incident_id)) if value
    }
    # Resolve exact permitted span text for each citation from the same resolved record set used by the answer.
    from .access import access_decision
    access_fn = db_access_decision if db_url else access_decision
    answer_records = resp.resolved_records if resp.resolved_records is not None else []
    index = {(r.source_id, r.version_id): r for r in answer_records}
    for c in payload["claims"]:
        for cit in c.get("citations", []):
            rec = index.get((cit["source_id"], cit["version_id"]))
            if rec and rec.spans.get(cit["span_id"]) and access_fn(demo_persona, rec).can_read:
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
    if (db_normalize_persona(demo_persona) if db_url else normalize_persona(demo_persona)) == "no_discover":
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
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Incident Evidence Desk</title>
<style>
:root{--ink:#18212f;--muted:#5b6b80;--line:#d9e0e8;--bg:#f4f6f8;--card:#fff;--accent:#1f5eff}
*{box-sizing:border-box}
body{font-family:system-ui,-apple-system,Segoe UI,Arial,sans-serif;margin:0;background:var(--bg);color:var(--ink);line-height:1.45}
.wrap{max-width:1120px;margin:0 auto;padding:20px;min-height:100dvh;display:flex;flex-direction:column}
header{margin-bottom:18px}
h1{font-size:26px;margin:0 0 4px}
.subtitle{margin:0;color:var(--muted);font-size:14px;max-width:860px}
.grid{display:block;flex:1;min-height:0}
.chat-card{height:clamp(530px,calc(100dvh - 155px),1000px);display:flex;flex-direction:column;min-height:0;padding:0;overflow:hidden}
.chat-heading{padding:14px 18px;border-bottom:1px solid var(--line)}
.chat-body{flex:1;min-height:0;overflow-y:auto;padding:14px 18px;overscroll-behavior:contain}
.composer{border-top:1px solid var(--line);padding:12px 18px;background:#fff}
.composer textarea{min-height:56px;max-height:160px}
.composer-row{display:flex;align-items:end;gap:12px;flex-wrap:wrap}
.persona-control{min-width:180px;max-width:240px;flex:1}
.persona-control label{margin:0 0 4px}
.composer-actions{margin-left:auto}
.secondary{margin-top:12px}
.evidence-dialog{width:min(680px,calc(100% - 24px));max-height:min(85dvh,800px);border:1px solid var(--line);border-radius:12px;padding:20px;box-shadow:0 20px 70px #14233b55}
.evidence-dialog::backdrop{background:#14233b99}
.evidence-dialog-header{display:flex;align-items:center;justify-content:space-between;gap:12px}
.evidence-dialog .evidence-box{display:block;overflow:auto;max-height:65dvh}
.stack{display:flex;flex-direction:column;gap:16px}
@media(max-width:600px){.wrap{padding:8px}.chat-card{height:calc(100dvh - 115px);min-height:400px}.chat-heading,.chat-body,.composer{padding:10px}.chat-message{max-width:100%!important}.persona-control{max-width:none}.composer-actions{margin-left:0}.composer-actions button{min-height:42px}}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px;box-shadow:0 1px 2px rgba(20,35,55,.04)}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.05em;color:#4b5b70;margin:0 0 12px}
label{display:block;font-size:12px;font-weight:600;color:#36465b;margin:10px 0 4px}
input,select,textarea{width:100%;padding:9px 10px;border:1px solid #b9c4d2;border-radius:6px;font:inherit;background:#fff;color:inherit}
textarea{min-height:84px;resize:vertical}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px}
@media(max-width:520px){.grid2{grid-template-columns:1fr}}
button.primary{margin-top:14px;padding:10px 14px;border:0;border-radius:7px;background:var(--accent);color:#fff;font:inherit;font-weight:600;cursor:pointer}
button.primary:disabled{opacity:.6;cursor:wait}
.hint{font-size:12px;color:var(--muted)}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:700}
.badge.neutral{background:#edf1f6;color:#39485c}
.badge.ok{background:#e4f5ea;color:#126436}
.badge.warn{background:#fff2d5;color:#784b00}
.badge.bad{background:#fde8e8;color:#9d1c1c}
.answer-paragraph{font-size:17px;line-height:1.75;margin:8px 0}
.chat-thread{display:flex;flex-direction:column;gap:12px;margin:16px 0}
.chat-message{padding:12px 14px;border-radius:12px;line-height:1.6;word-break:break-word}
.chat-message.user{align-self:flex-end;background:#e8f0ff;max-width:86%}
.chat-message.assistant{align-self:flex-start;background:#f4f6f8;max-width:94%}
.claim-part{display:inline}
.claim-part + .claim-part{margin-left:.35em}
.citations{list-style:none;padding:0;margin:8px 0 0;display:flex;flex-direction:column;gap:6px}
.citation-btn{display:inline-block;width:fit-content;text-align:left;border:1px solid #c9d7ea;border-radius:6px;background:#f4f8ff;color:#173d70;padding:5px 8px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;cursor:pointer}
.citation-btn:hover{background:#e8f1ff}
.citation-btn:focus-visible,button:focus-visible,textarea:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #1f5eff;outline-offset:2px}
.citation-btn.inline{padding:1px 5px;margin-left:4px;vertical-align:baseline}
.evidence-box{margin-top:12px;padding:12px;border:1px solid #c9dcf5;border-radius:8px;background:#f7fbff;display:none}
.evidence-label{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:#244b78;margin-bottom:6px;word-break:break-word}
.span-text{white-space:pre-wrap;word-break:break-word}
.empty-state{padding:14px;border:1px dashed #c9d3df;border-radius:8px;color:#526174;background:#fafcff}
.error{background:#fff5f5;border:1px solid #f0b8b8;color:#8d1f1f;border-radius:8px;padding:12px;margin-top:12px;display:none}
.error strong{display:block;margin-bottom:4px}
details.card{margin-top:16px}
summary{cursor:pointer;font-weight:600}
pre{white-space:pre-wrap;word-break:break-word;background:#f6f8fa;padding:12px;border-radius:8px;font-size:12px;max-height:280px;overflow:auto}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-bottom:12px}
.kpi{border:1px solid #e1e7ef;border-radius:8px;padding:10px}
.kpi-label{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.kpi-value{font-size:19px;font-weight:700;margin-top:2px}
.event-list{list-style:none;padding:0;margin:8px 0 0;display:flex;flex-direction:column;gap:8px}
.event-item{border:1px solid #e1e7ef;border-radius:8px;padding:10px;font-size:13px}
.pill{display:inline-block;padding:1px 7px;border-radius:999px;background:#eef2f7;font-size:11px;margin:2px 4px 2px 0}
</style></head><body>
<div class="wrap">
  <header>
    <h1>Incident Evidence Desk</h1>
    <p class="subtitle">Ask about an incident in your own words. This read-only demo uses fictional evidence; the role selector is simulated, not authentication.</p>
  </header>

  <div class="grid">
    <section class="card chat-card" aria-label="Incident conversation">
      <div class="chat-heading row" style="justify-content:space-between"><h2 style="margin:0">Conversation</h2><span id="outcome" class="badge neutral">Ready</span></div>
      <div id="chatBody" class="chat-body" role="log" aria-label="Conversation" aria-live="polite">
      <div id="answerEmpty" class="empty-state">Ask a question to see a short answer with precise, permitted citations.</div>
      <div id="claims" class="chat-thread"></div>
      <div id="unresolved"></div><div id="errorBox" class="error" role="alert"></div>
      </div>
      <div class="composer">
        <label for="question">Message</label>
        <textarea id="question" placeholder="For example: Who owned checkout at 2:14 a.m. UTC on 1 March 2026?"></textarea>
        <div class="composer-row"><div class="persona-control"><label for="demo_persona">View as (simulated; not a login)</label><select id="demo_persona"><option value="on_call_engineer">On-call engineer</option><option value="discover_only_engineer">Discover-only engineer</option><option value="public">Public</option><option value="security_reviewer">Security reviewer</option></select></div>
        <div class="row composer-actions"><button class="primary" id="askBtn" type="button">Send</button><button id="newBtn" type="button">New question</button></div></div>
        <p class="hint">Enter sends; Shift+Enter adds a line. Historical questions need a UTC date and time.</p>
      </div>
    </section>
  </div>
  <dialog id="evidenceDialog" class="evidence-dialog" aria-labelledby="evidenceTitle">
    <div class="evidence-dialog-header"><h2 id="evidenceTitle">Exact evidence</h2><button id="closeEvidence" type="button">Close</button></div>
    <p class="hint" id="evidenceHint">Evidence for the selected citation.</p><div id="evidenceEmpty" class="empty-state">No evidence selected.</div>
    <div id="citation-detail" class="evidence-box"></div>
  </dialog>
  <details class="card secondary"><summary>Recent questions on this browser</summary><div id="recentQuestions"></div><button id="clearHistory" type="button">Clear questions</button><p class="hint">Only short nonrestricted questions are saved in this browser. Reopen to ask again using current evidence and the selected simulated view. No answers or evidence are saved. This is not an authenticated company history.</p></details>
  <div class="grid secondary">
    <details class="card">
      <summary>How this answer was reached</summary>
      <p class="hint">Request ID: <code id="requestId">-</code></p>
      <p class="hint" id="snapshotLine">No request yet.</p>
      <pre id="diagnostics">No diagnostics yet.</pre>
    </details>

    <details class="card">
      <summary>Demo metrics (this server instance)</summary>
      <p class="hint" id="dashboardScope">Loading metrics for the selected persona...</p>
      <div id="dashboard"></div>
    </details>
  </div>
</div>

<script>
const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];
const $ = (id) => document.getElementById(id);

function readableUtc(value) {
  if (!value) return 'unknown time';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  const hh = d.getUTCHours() % 12 || 12;
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  return hh + ':' + mm + (d.getUTCHours() < 12 ? ' a.m.' : ' p.m.') + ' UTC on ' + d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
}

function setBadge(text, cls) {
  const badge = $('outcome');
  badge.textContent = text;
  badge.className = 'badge ' + (cls || 'neutral');
}

function clearCitation(message) {
  const dialog = $('evidenceDialog');
  if (dialog.open) dialog.close();
  const box = $('citation-detail');
  box.replaceChildren();
  box.style.display = 'none';
  $('evidenceEmpty').style.display = 'block';
  $('evidenceEmpty').textContent = message || 'No evidence selected.';
  $('evidenceHint').textContent = 'Select a citation in the answer to inspect the exact evidence your selected persona may see.';
}

function resetAnswer(message) {
  setBadge('No request yet', 'neutral');
  $('requestId').textContent = '-';
  $('claims').replaceChildren();
  $('unresolved').replaceChildren();
  const err = $('errorBox');
  err.replaceChildren();
  err.style.display = 'none';
  $('snapshotLine').textContent = 'No request yet.';
  $('diagnostics').textContent = 'No diagnostics yet.';
  const empty = $('answerEmpty');
  empty.style.display = 'block';
  empty.textContent = message || 'Ask a question to see a short answer with precise, permitted citations.';
  clearCitation();
}

function showCitation(label, cit) {
  if (!cit.span_text) return;
  const box = $('citation-detail');
  box.replaceChildren();
  box.style.display = 'block';
  const title = document.createElement('div');
  title.className = 'evidence-label';
  title.textContent = label;
  box.appendChild(title);
  const span = document.createElement('div');
  span.className = 'span-text';
  span.textContent = cit.span_text || 'No permitted text for this persona';
  box.appendChild(span);
  if (cit.locator) {
    const locator = document.createElement('div');
    locator.className = 'hint';
    locator.style.marginTop = '6px';
    locator.textContent = 'Locator: ' + cit.locator;
    box.appendChild(locator);
  }
  $('evidenceEmpty').style.display = 'none';
  $('evidenceHint').textContent = 'Showing the exact permitted evidence for the selected citation.';
  $('evidenceDialog').showModal();
  $('closeEvidence').focus();
}
$('closeEvidence').addEventListener('click', () => $('evidenceDialog').close());
$('evidenceDialog').addEventListener('click', (event) => {
  if (event.target === $('evidenceDialog')) $('evidenceDialog').close();
});

function outcomeClass(outcome, status) {
  if (outcome === 'ANSWERED') return 'ok';
  if (outcome === 'ACCESS_REQUIRED' || outcome === 'CLARIFICATION_NEEDED') return 'warn';
  if (outcome === 'UNAVAILABLE' || status >= 400) return 'bad';
  return 'neutral';
}

const OUTCOME_LABELS = {
  ANSWERED: 'Answered', ACCESS_REQUIRED: 'Access needed',
  CLARIFICATION_NEEDED: 'One more detail', NEEDS_REVIEW: 'Needs review',
  INSUFFICIENT_EVIDENCE: 'Not enough evidence', UNSUPPORTED_REQUEST: 'Outside this demo',
  UNAVAILABLE: 'Evidence unavailable'
};
let pending = null;
let knownContext = {};
const HISTORY_KEY = 'incident-desk-demo-questions-v1';
// Allow only short, supported, synthetic questions. Never retain clarification replies or answers.
function safeQuestion(q) {
  if (typeof q !== 'string' || q.length > 180) return false;
  // Store only fixed synthetic question shapes; arbitrary free text may contain confidential details.
  const shapes = [
    /^Who (?:owned|owns) (?:checkout|payments|orders|inventory|notifications|auth|catalog|shipping) at [a-z0-9 :.,-]+ UTC (?:on )?[0-9]{1,2} [A-Za-z]+ [0-9]{4}[?]$/i,
    /^What does the (?:checkout|payments|orders|inventory|notifications|auth|catalog|shipping) timeout runbook recommend[?]$/i,
    /^What alerts fired for (?:checkout|payments|orders|inventory|notifications|auth|catalog|shipping)[?]$/i
  ];
  return shapes.some(pattern => pattern.test(q));
}
function readQuestions() {
  try {
    const saved = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
    const safe = Array.isArray(saved) ? saved.filter(safeQuestion).slice(-20) : [];
    if (JSON.stringify(safe) !== JSON.stringify(saved)) localStorage.setItem(HISTORY_KEY, JSON.stringify(safe));
    return safe;
  }
  catch (e) { return []; }
}
function saveQuestion(q) {
  if (!safeQuestion(q)) return;
  try { localStorage.setItem(HISTORY_KEY, JSON.stringify([...readQuestions(), q].slice(-20))); }
  catch (e) { /* private mode may disable storage; the conversation still works */ }
  showRecentQuestions();
}
function showRecentQuestions() {
  const root = $('recentQuestions');
  root.replaceChildren();
  for (const question of readQuestions().slice().reverse()) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = question;
    button.style.display = 'block';
    button.style.margin = '6px 0';
    button.addEventListener('click', () => { invalidateConversation(); resetAnswer(); $('question').value = question; $('question').focus(); });
    root.appendChild(button);
  }
}

function render(data, status) {
  const claims = data.claims || [];
  $('answerEmpty').style.display = 'none';
  setBadge(OUTCOME_LABELS[data.outcome] || 'Could not answer', outcomeClass(data.outcome, status));
  $('requestId').textContent = data.request_id || '-';
  const snap = (data.basis && (data.basis.as_known_at || data.basis.snapshot_at)) || 'n/a';
  const view = (data.basis && data.basis.time_view) ? data.basis.time_view : 'n/a';
  $('snapshotLine').textContent = view === 'latest_available'
    ? 'Evidence: latest published revision ' + ((data.basis && data.basis.revision_id) || '?')
    : 'Evidence as known at ' + (data.basis && data.basis.as_known_at ? readableUtc(data.basis.as_known_at) : snap);

  const claimsRoot = $('claims');
  const assistant = document.createElement('div');
  assistant.className = 'chat-message assistant';
  const answer = document.createElement('p');
  answer.className = 'answer-paragraph';
  let evidenceNumber = 0;
  for (const c of claims) {
    const part = document.createElement('span');
    part.className = 'claim-part';

    const sentence = document.createElement('span');
    sentence.textContent = c.display_text || c.text || '';
    part.appendChild(sentence);

    const citations = c.citations || [];
    if (citations.length) {
      for (const cit of citations) {
        evidenceNumber += 1;
        const label = cit.source_id + '@' + cit.version_id + '#' + cit.span_id;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'citation-btn inline';
        btn.textContent = '[' + evidenceNumber + ']';
        btn.title = label;
        btn.setAttribute('aria-label', 'Inspect evidence ' + evidenceNumber + ': ' + label);
        btn.addEventListener('click', () => showCitation(label, cit));
        part.appendChild(btn);
      }
    }
    answer.appendChild(part);
  }
  if (claims.length) assistant.appendChild(answer);

  const unresolvedRoot = document.createElement('div');
  if ((data.unresolved || []).length) {
    const heading = document.createElement('h3');
    heading.style.fontSize = '13px';
    heading.textContent = 'To finish your question:';
    unresolvedRoot.appendChild(heading);
    const list = document.createElement('ul');
    list.style.margin = '4px 0 0';
    list.style.paddingLeft = '18px';
    for (const item of data.unresolved) {
      const li = document.createElement('li');
      li.textContent = item.reason || 'Please add the missing detail.';
      list.appendChild(li);
    }
    unresolvedRoot.appendChild(list);
  }
  assistant.appendChild(unresolvedRoot);
  claimsRoot.appendChild(assistant);
  $('chatBody').scrollTop = $('chatBody').scrollHeight;

  $('diagnostics').textContent = JSON.stringify({
    request_id: data.request_id,
    basis: data.basis,
    diagnostics: data.diagnostics,
    safe_next_step: data.safe_next_step
  }, null, 2);
}

function renderError(status, data) {
  $('answerEmpty').style.display = 'none';
  $('unresolved').replaceChildren();
  clearCitation();
  const err = $('errorBox');
  err.replaceChildren();
  err.style.display = 'block';

  const title = document.createElement('strong');
  title.textContent = status ? 'Request failed (HTTP ' + status + ')' : 'Request failed';
  err.appendChild(title);

  const message = document.createElement('div');
  if (data && data.error === 'invalid_timestamp') {
    message.textContent = 'Invalid timestamp' + (data.field ? ' in ' + data.field : '') + ': ' + (data.detail || 'use an ISO-8601 time with a timezone.');
  } else if (data && data.outcome === 'UNAVAILABLE') {
    const reason = data.unresolved && data.unresolved[0] && data.unresolved[0].reason;
    message.textContent = reason || data.safe_next_step || 'A required evidence source is unavailable.';
  } else {
    message.textContent = (data && (data.detail || data.error || data.safe_next_step)) || 'Could not reach /ask. Check that the local server is running.';
  }
  err.appendChild(message);

  if (data && data.safe_next_step && data.outcome === 'UNAVAILABLE') {
    const next = document.createElement('div');
    next.style.marginTop = '6px';
    next.textContent = data.safe_next_step;
    err.appendChild(next);
  }
  if (data && data.request_id) $('requestId').textContent = data.request_id;
  const label = (data && OUTCOME_LABELS[data.outcome]) || 'Request failed';
  setBadge(label, 'bad');
  $('diagnostics').textContent = JSON.stringify({ request_id: data && data.request_id, basis: data && data.basis, diagnostics: data && data.diagnostics, safe_next_step: data && data.safe_next_step }, null, 2);
}

function addKpi(root, label, value) {
  const box = document.createElement('div');
  box.className = 'kpi';
  const l = document.createElement('div');
  l.className = 'kpi-label';
  l.textContent = label;
  const v = document.createElement('div');
  v.className = 'kpi-value';
  v.textContent = value;
  box.appendChild(l);
  box.appendChild(v);
  root.appendChild(box);
}

function renderDashboard(data) {
  const root = $('dashboard');
  root.replaceChildren();
  const scope = data.persona_scope || 'selected persona';
  $('dashboardScope').textContent = 'Persona scope: ' + scope + ' · since process start (' + readableUtc(data.started_at) + ') · in-memory only, not persistent or cross-worker.';

  if (!data.requests_total) {
    const empty = document.createElement('div');
    empty.className = 'empty-state';
    empty.textContent = 'No requests recorded for this persona since process start. Counts reset when the server restarts.';
    root.appendChild(empty);
    return;
  }

  const kpis = document.createElement('div');
  kpis.className = 'kpis';
  addKpi(kpis, 'Requests', String(data.requests_total));
  const errors = data.error_counts || {};
  const errorTotal = Object.values(errors).reduce((sum, n) => sum + Number(n || 0), 0);
  addKpi(kpis, 'Errors', String(errorTotal));
  const durations = data.duration_ms || {};
  addKpi(kpis, 'p50 latency', String(durations.p50 ?? 0) + ' ms');
  addKpi(kpis, 'p95 latency', String(durations.p95 ?? 0) + ' ms');
  addKpi(kpis, 'Max latency', String(durations.max ?? 0) + ' ms');
  root.appendChild(kpis);
  const latencyNote = document.createElement('p');
  latencyNote.className = 'hint';
  latencyNote.textContent = 'Latency sample: ' + (durations.count ?? 0) +
    ' requests in this function instance. With few requests, p50 and p95 may match and are not a service-wide measure.';
  root.appendChild(latencyNote);

  const outcomeLine = document.createElement('div');
  outcomeLine.className = 'hint';
  const outcomeCounts = data.outcome_counts || {};
  const outcomeNames = Object.keys(outcomeCounts);
  outcomeLine.textContent = 'Outcomes: ' + (outcomeNames.length ? outcomeNames.map((k) => k + ' ' + outcomeCounts[k]).join(' · ') : 'none recorded');
  root.appendChild(outcomeLine);

  const errorLine = document.createElement('div');
  errorLine.className = 'hint';
  const errorNames = Object.keys(errors);
  errorLine.textContent = 'Error types: ' + (errorNames.length ? errorNames.map((k) => k + ' ' + errors[k]).join(' · ') : 'none recorded');
  root.appendChild(errorLine);

  const heading = document.createElement('h3');
  heading.style.fontSize = '13px';
  heading.style.margin = '12px 0 0';
  heading.textContent = 'Recent events';
  root.appendChild(heading);

  const events = data.recent_events || [];
  if (!events.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-state';
    empty.style.marginTop = '8px';
    empty.textContent = 'No recent events recorded.';
    root.appendChild(empty);
    return;
  }
  const list = document.createElement('ul');
  list.className = 'event-list';
  for (const e of events) {
    const li = document.createElement('li');
    li.className = 'event-item';
    const head = document.createElement('div');
    head.className = 'row';
    const rid = document.createElement('code');
    rid.textContent = e.request_id || 'request';
    const outcome = document.createElement('span');
    outcome.className = 'pill';
    outcome.textContent = (e.outcome || 'UNKNOWN') + ' · HTTP ' + (e.http_status ?? '-');
    const duration = document.createElement('span');
    duration.className = 'pill';
    duration.textContent = String(e.duration_ms ?? 0) + ' ms';
    head.appendChild(rid);
    head.appendChild(outcome);
    head.appendChild(duration);
    if (e.access) {
      const access = document.createElement('span');
      access.className = 'pill';
      access.textContent = String(e.access);
      head.appendChild(access);
    }
    li.appendChild(head);
    if (Array.isArray(e.stages) && e.stages.length) {
      const stages = document.createElement('div');
      stages.className = 'hint';
      stages.style.marginTop = '4px';
      stages.textContent = 'Stages: ' + e.stages.map((s) => s.stage + ' (' + s.status + ')').join(' → ');
      li.appendChild(stages);
    }
    list.appendChild(li);
  }
  root.appendChild(list);
}

async function loadMetrics() {
  const persona = $('demo_persona').value;
  const root = $('dashboard');
  try {
    const r = await fetch('/metrics?persona=' + encodeURIComponent(persona));
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const data = await r.json();
    if (persona !== $('demo_persona').value) return;
    renderDashboard(data);
  } catch (e) {
    root.replaceChildren();
    const empty = document.createElement('div');
    empty.className = 'empty-state';
    empty.textContent = 'Could not load metrics for this persona.';
    root.appendChild(empty);
  }
}

async function ask() {
  const btn = $('askBtn');
  const message = $('question').value.trim();
  if (!message) { $('question').focus(); return; }
  const pendingAtSend = pending;
  const activeQuestion = pendingAtSend ? pendingAtSend.question : message;
  const generationAtSend = generation;
  const controller = new AbortController();
  activeRequest = controller;
  const personaAtSend = $('demo_persona').value;
  btn.disabled = true;
  btn.textContent = 'Checking evidence...';
  $('answerEmpty').style.display = 'none';
  $('errorBox').style.display = 'none';
  clearCitation();
  const userMessage = document.createElement('div');
  userMessage.className = 'chat-message user';
  userMessage.textContent = message;
  $('claims').appendChild(userMessage);
  $('question').value = '';
  const body = {
    question: message,
    conversation_context: knownContext,
    pending_question: pendingAtSend ? activeQuestion : null,
    pending_missing: pendingAtSend ? pendingAtSend.missing : null,
    demo_persona: personaAtSend || null
  };
  try {
    const r = await fetch('/ask', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), signal: controller.signal});
    let data = null;
    try { data = await r.json(); } catch (e) { data = {error: 'invalid_response'}; }
    if (generationAtSend !== generation || personaAtSend !== $('demo_persona').value) return;
    if (!r.ok) renderError(r.status, data);
    else {
      knownContext = data.conversation_context || knownContext;
      const missing = (data.unresolved || []).find(x => x.missing);
      pending = missing ? {question: activeQuestion, missing: missing.missing} : null;
      if (!pendingAtSend && data.outcome !== 'ACCESS_REQUIRED' &&
          !data.claims?.some(c => c.claim_type === 'restricted_note_summary')) saveQuestion(message);
      render(data, r.status);
    }
  } catch (e) {
    if (generationAtSend === generation && personaAtSend === $('demo_persona').value && e.name !== 'AbortError') {
      renderError(0, {error: 'network_error', detail: 'Could not reach /ask. Check that the local server is running.'});
    }
  } finally {
    if (generationAtSend === generation) {
      activeRequest = null;
      btn.disabled = false;
      btn.textContent = 'Send';
      await loadMetrics();
    }
  }
}

let generation = 0;
let activeRequest = null;
function invalidateConversation() {
  generation++;
  if (activeRequest) activeRequest.abort();
  activeRequest = null;
  $('askBtn').disabled = false;
  $('askBtn').textContent = 'Send';
  pending = null;
  knownContext = {};
  clearCitation();
}
$('askBtn').addEventListener('click', ask);
$('question').addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); if (!$('askBtn').disabled) ask(); }
});
$('newBtn').addEventListener('click', () => { invalidateConversation(); resetAnswer(); $('question').focus(); });
$('clearHistory').addEventListener('click', () => { try { localStorage.removeItem(HISTORY_KEY); } catch (e) {} showRecentQuestions(); });
$('demo_persona').addEventListener('change', () => {
  invalidateConversation();
  resetAnswer('Persona changed. The previous answer and evidence were cleared for the selected persona.');
  loadMetrics();
});
showRecentQuestions();
loadMetrics();
</script></body></html>"""

DASHBOARD_HTML = """<!doctype html><html><head><meta charset='utf-8'><title>Dashboard</title></head>
<body><p>Dashboard is integrated into <a href='/'>/</a> (same visibility policy).</p></body></html>"""
