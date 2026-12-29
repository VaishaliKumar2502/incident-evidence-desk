from __future__ import annotations

import json
import logging
import os
import re
from time import perf_counter
from typing import Any, Optional

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .access import normalize_persona
from .db import conversations as conv_store
from .db.ask import RevisionUnavailableError, db_access_decision, db_normalize_persona, handle_db_request as handle_db_ask
from .db.postgres import connect as db_connect
from .domain import AskRequest, Outcome, parse_utc
from .question_context import (
    infer_context,
    is_clarification_reply,
    is_latest_accept,
    is_latest_decline,
    is_repeat_without_time,
    is_unknown_reply,
)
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


def _conversation_db_url() -> str:
    url = _db_url()
    if not url:
        raise RevisionUnavailableError("conversation persistence requires PostgreSQL")
    return url


def _session_token(request: Request, body_token: str | None = None) -> str | None:
    return request.headers.get("X-Demo-Session") or body_token


OFFSETLESS_ISO = re.compile(
    r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?=[^\d:+Zz-]|$)"
)


def _offsetless_timestamp(question: str) -> str | None:
    match = OFFSETLESS_ISO.search(question or "")
    return match.group() if match else None


PUBLIC_CUTOFF_SENTINEL = "9999-12-31T23:59:59Z"


def _strip_public_cutoff(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: None if v == PUBLIC_CUTOFF_SENTINEL and k in {"as_known_at", "snapshot_at", "effective_to", "event_time", "action_time"} else _strip_public_cutoff(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_strip_public_cutoff(v) for v in value]
    if isinstance(value, str):
        return None if value == PUBLIC_CUTOFF_SENTINEL else value
    return value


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
    conversation_id: Optional[str] = Field(default=None, max_length=64)
    session_token: Optional[str] = Field(default=None, max_length=128)

    model_config = {"extra": "forbid"}


class ConversationBody(BaseModel):
    persona: str = Field(default="on_call_engineer", max_length=64)
    session_token: Optional[str] = Field(default=None, max_length=128)

    model_config = {"extra": "forbid"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _unavailable_conversations() -> JSONResponse:
    return JSONResponse(status_code=503, content={
        "error": "unavailable",
        "detail": "Conversation history requires the published PostgreSQL database.",
    })


def _bad_session() -> JSONResponse:
    return JSONResponse(status_code=404, content={"error": "conversation_not_found", "detail": "Conversation not found."})


DEMO_PERSONAS = frozenset({"public", "discover_only_engineer", "on_call_engineer", "security_reviewer"})


@app.post("/conversations")
def create_conversation_endpoint(body: ConversationBody, request: Request) -> JSONResponse:
    persona = (body.persona or "").strip().lower()
    if persona not in DEMO_PERSONAS:
        return JSONResponse(status_code=400, content={"error": "invalid_persona"})
    try:
        token_hash = conv_store.hash_session_token(_session_token(request, body.session_token))
        db_url = _conversation_db_url()
    except conv_store.ConversationAccessError:
        return _bad_session()
    except RevisionUnavailableError:
        return _unavailable_conversations()
    try:
        with db_connect(db_url) as conn:
            with conn.transaction():
                conversation = conv_store.create_conversation(conn, token_hash, persona)
    except psycopg.Error:
        return _unavailable_conversations()
    return JSONResponse(status_code=201, content=conversation)


@app.get("/conversations")
def list_conversations_endpoint(request: Request, persona: str = "on_call_engineer") -> JSONResponse:
    if persona not in DEMO_PERSONAS:
        return JSONResponse(status_code=400, content={"error": "invalid_persona"})
    try:
        token_hash = conv_store.hash_session_token(_session_token(request))
        db_url = _conversation_db_url()
    except conv_store.ConversationAccessError:
        return _bad_session()
    except RevisionUnavailableError:
        return _unavailable_conversations()
    try:
        with db_connect(db_url) as conn:
            items = conv_store.list_conversations(conn, token_hash, persona=persona)
    except psycopg.Error:
        return _unavailable_conversations()
    return JSONResponse(status_code=200, content={"conversations": items})


@app.get("/conversations/{conversation_id}")
def get_conversation_endpoint(conversation_id: str, request: Request, persona: str) -> JSONResponse:
    if persona not in DEMO_PERSONAS:
        return JSONResponse(status_code=400, content={"error": "invalid_persona"})
    try:
        token_hash = conv_store.hash_session_token(_session_token(request))
        conv_id = conv_store.validate_conversation_id(conversation_id)
        db_url = _conversation_db_url()
    except conv_store.ConversationAccessError:
        return _bad_session()
    except RevisionUnavailableError:
        return _unavailable_conversations()
    try:
        with db_connect(db_url) as conn:
            conversation = conv_store.get_conversation(conn, conv_id, token_hash, persona=persona)
    except psycopg.Error:
        return _unavailable_conversations()
    if conversation is None:
        return _bad_session()
    return JSONResponse(status_code=200, content=conversation)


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


class _ConversationPersistError(RuntimeError):
    pass


def _persist_turn_atomic(
    *,
    token_hash: str,
    conv_id: str | None,
    conv_db_url: str,
    persona: str,
    turn_kwargs: dict[str, Any],
) -> tuple[str | None, dict[str, Any] | None]:
    try:
        with db_connect(conv_db_url) as conn:
            with conn.transaction():
                target_id = conv_id
                if target_id is None:
                    if persona not in DEMO_PERSONAS:
                        raise _ConversationPersistError("unsupported conversation persona")
                    created = conv_store.create_conversation(conn, token_hash, persona)
                    target_id = created["conversation_id"]
                updated = conv_store.append_turn(
                    conn, target_id, token_hash, persona=persona, **turn_kwargs
                )
                if updated is None or target_id is None:
                    raise _ConversationPersistError("turn was not appended")
    except (psycopg.Error, _ConversationPersistError):
        return conv_id, None
    return target_id, updated


def _request_diagnostics_for_storage(payload: dict[str, Any]) -> dict[str, Any]:
    diag = dict(payload.get("diagnostics") or {})
    basis = payload.get("basis") or {}
    if isinstance(basis.get("revision_id"), int) and not isinstance(basis.get("revision_id"), bool):
        diag["revision_id"] = basis["revision_id"]
    if isinstance(basis.get("evidence_mode"), str):
        diag["evidence_mode"] = basis["evidence_mode"]
    if isinstance(payload.get("outcome"), str):
        diag["outcome"] = payload["outcome"]
    return diag


@app.post("/ask")
def ask(body: AskBody, request: Request) -> JSONResponse:
    request_id = new_request_id()
    started = perf_counter()
    trace: list[dict[str, Any]] = []
    demo_persona = body.demo_persona or body.viewer or "on_call_engineer"
    conversation: dict[str, Any] | None = None
    token_hash: str | None = None
    conv_id: str | None = None
    conv_db_url: str | None = None

    if body.conversation_id or body.session_token or _session_token(request):
        try:
            token_hash = conv_store.hash_session_token(_session_token(request, body.session_token))
            conv_db_url = _conversation_db_url()
            if body.conversation_id:
                conv_id = conv_store.validate_conversation_id(body.conversation_id)
                with db_connect(conv_db_url) as conn:
                    conversation = conv_store.get_conversation(conn, conv_id, token_hash, persona=demo_persona)
                if conversation is None:
                    return _bad_session()
        except conv_store.ConversationAccessError:
            return _bad_session()
        except RevisionUnavailableError:
            return _unavailable_conversations()
        except psycopg.Error:
            return _unavailable_conversations()

    prior_context = conversation["context"] if conversation is not None else body.conversation_context
    raw_pending_question = (conversation["pending_question"] if conversation is not None else None) or body.pending_question
    raw_pending_missing = (conversation["pending_missing"] if conversation is not None else None) or body.pending_missing
    clarification_reply = bool(raw_pending_question and raw_pending_missing and is_clarification_reply(
        body.question, raw_pending_question, raw_pending_missing))
    pending_question = raw_pending_question if clarification_reply else None
    pending_missing = raw_pending_missing if clarification_reply else None
    latest_requested = bool(pending_question and pending_missing in {"event_time", "action_time"} and is_latest_accept(body.question))
    unknown_reply = bool(not latest_requested and pending_question and pending_missing and (
        is_unknown_reply(body.question)
        or is_repeat_without_time(body.question, pending_question, pending_missing)
        or (pending_missing in {"event_time", "action_time"} and is_latest_decline(body.question))
    ))

    if unknown_reply:
        if pending_missing == "event_time":
            message = (
                "No problem. Ownership can change over time, and I can check the latest published "
                "ownership record instead. Reply with \"check the latest record\" to use the latest "
                "owner in the published registry, or provide the UTC date and time if you prefer the historical answer."
            )
        elif pending_missing == "action_time":
            message = (
                "No problem. Approval can change over time, and I can check the latest published "
                "approval record instead. Reply with \"check the latest record\" to use the latest "
                "approval state in the published registry, or provide the UTC action time if you need the state at a specific moment."
            )
        elif pending_missing == "incident_id":
            known_service = (prior_context or {}).get("service_id") or body.service_id or body.service
            if known_service:
                message = f"No problem — you don't need the exact incident ID. Approximately when (in UTC) did the {known_service} incident occur, or what alert did you see?"
            else:
                message = "No problem — you don't need the exact incident ID. Which service was affected by the incident you want to roll back?"
        else:
            missing_name = {
                "incident_id": "the incident ID",
                "service_id": "the affected service",
            }.get(pending_missing, "one more detail")
            message = (
                f"No problem. If you don't know {missing_name}, tell me what you do know "
                f"(for example the affected service, approximate UTC time, or an alert/symptom you saw) and I'll help you narrow it down."
            )
        payload = {
            "outcome": "CLARIFICATION_NEEDED",
            "complete": False,
            "claims": [{
                "claim_type": "clarification",
                "status": "CLARIFICATION_NEEDED",
                "text": message,
                "display_text": message,
                "citations": [],
                "relevant_times": {},
                "basis": {"missing": pending_missing},
            }],
            "unresolved": [{"task": "clarification", "status": "CLARIFICATION_NEEDED", "reason": message, "missing": pending_missing}],
            "basis": {"question_kind": ["clarification"], "demo_persona_simulated": True},
            "safe_next_step": message,
            "request_id": request_id,
            "diagnostics": {"request_id": request_id, "duration_ms": int((perf_counter() - started) * 1000), "stages": [], "visibility_note": "Diagnostics are synthetic/access-filtered; raw question text is not logged."},
            "conversation_context": {
                key: value for key, value in (
                    ("service_id", (prior_context or {}).get("service_id") or body.service_id or body.service),
                    ("incident_id", (prior_context or {}).get("incident_id") or body.incident_id),
                ) if value
            },
        }
        # Persist only when an existing conversation or a session token is present; creation is atomic with the turn.
        if token_hash and conv_db_url and (conversation is not None or demo_persona in DEMO_PERSONAS):
            saved_id, updated = _persist_turn_atomic(
                token_hash=token_hash,
                conv_id=conv_id,
                conv_db_url=conv_db_url,
                persona=demo_persona,
                turn_kwargs={
                    "user_content": body.question,
                    "assistant_content": message,
                    "citations": [],
                    "claims": payload["claims"],
                    "outcome": "CLARIFICATION_NEEDED",
                    "complete": False,
                    "basis": payload["basis"],
                    "context": dict(prior_context or {}),
                    "pending_question": pending_question,
                    "pending_missing": pending_missing,
                    "diagnostics": _request_diagnostics_for_storage(payload),
                },
            )
            if updated is not None:
                payload["conversation"] = updated
            else:
                payload["conversation_warning"] = "Conversation could not be saved; retry if you need to reopen it later."
            payload["conversation_id"] = saved_id
        else:
            payload["conversation_id"] = conv_id
        return JSONResponse(status_code=200, content=payload)

    inferred = infer_context(body.question, prior_context,
                             pending_question=pending_question, pending_missing=pending_missing)
    service_id = body.service_id or body.service or inferred.get("service_id")
    event_time = body.event_time or body.incident_time or inferred.get("event_time")
    action_time = body.action_time or inferred.get("action_time")
    incident_id = body.incident_id or inferred.get("incident_id")
    as_known_at_utc = body.as_known_at_utc or inferred.get("as_known_at_utc")
    action = body.action or body.proposed_action
    if latest_requested and pending_question:
        # Continue original question with latest-available view; do not invent a fake historical time.
        event_time = None
        action_time = None
        as_known_at_utc = None

    offsetless = _offsetless_timestamp(body.question)
    if offsetless:
        duration_ms = int((perf_counter() - started) * 1000)
        _log_event(request_id, "INVALID_INPUT", 422, duration_ms, [], demo_persona)
        telemetry.record({
            "request_id": request_id, "outcome": "INVALID_INPUT", "http_status": 422,
            "persona": demo_persona,
            "duration_ms": duration_ms, "question_kind": ["validation"],
            "stages": [{"stage": "validate", "status": "error", "duration_ms": duration_ms}],
        })
        return JSONResponse(status_code=422, content={
            "error": "invalid_timestamp", "field": "question",
            "detail": f"'{offsetless}' needs an explicit timezone (such as Z or +00:00), for example '{offsetless}Z'.",
            "request_id": request_id,
        })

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
        question=pending_question or body.question,
        incident_id=incident_id,
        service_id=service_id,
        event_time=event_time,
        action_time=action_time,
        time_view=body.time_view or ("as_known_at_T" if as_known_at_utc else ("latest_available" if latest_requested else None)),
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
    payload = _strip_public_cutoff(payload)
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

    if token_hash and conv_db_url and (conversation is not None or demo_persona in DEMO_PERSONAS):
        stored_context = dict(prior_context or {})
        for key, value in (("service_id", service_id), ("incident_id", incident_id),
                           ("event_time", event_time), ("action_time", action_time),
                           ("as_known_at_utc", as_known_at_utc)):
            if value:
                stored_context[key] = value
        missing = next((u.get("missing") for u in payload.get("unresolved", []) if u.get("missing")), None)
        next_pending_question = req.question if missing else None
        pieces: list[str] = []
        for c in payload["claims"]:
            text_piece = (c.get("display_text") or c.get("text") or "").strip()
            if text_piece and text_piece not in pieces:
                pieces.append(text_piece)
        if not pieces:
            for u in payload.get("unresolved", []):
                text_piece = (u.get("reason") or "").strip()
                if text_piece and text_piece not in pieces:
                    pieces.append(text_piece)
        impact_note_text = (payload.get("basis") or {}).get("impact_note") or ""
        if isinstance(impact_note_text, str) and impact_note_text.strip() and impact_note_text.strip() not in pieces:
            pieces.append(impact_note_text.strip())
        next_step_text = (payload.get("safe_next_step") or "").strip()
        if not payload.get("complete") and next_step_text and next_step_text not in pieces:
            pieces.append(next_step_text)
        assistant_content = "\n\n".join(pieces)
        seen_cites: set[str] = set()
        stored_citations: list[dict[str, Any]] = []
        for c in payload["claims"]:
            for cit in c.get("citations", []):
                label = f"{cit['source_id']}@{cit['version_id']}#{cit['span_id']}"
                if label not in seen_cites:
                    seen_cites.add(label)
                    stored_citations.append(cit)
        saved_id, updated = _persist_turn_atomic(
            token_hash=token_hash,
            conv_id=conv_id,
            conv_db_url=conv_db_url,
            persona=demo_persona,
            turn_kwargs={
                "user_content": body.question,
                "assistant_content": assistant_content,
                "citations": stored_citations,
                "claims": payload.get("claims", []),
                "outcome": resp.outcome.value,
                "complete": bool(payload.get("complete")),
                "basis": payload.get("basis", {}),
                "context": stored_context,
                "pending_question": next_pending_question,
                "pending_missing": missing,
                "diagnostics": _request_diagnostics_for_storage(payload),
            },
        )
        if updated is not None:
            payload["conversation"] = updated
        else:
            payload["conversation_warning"] = "Conversation could not be saved; retry if you need to reopen it later."
        payload["conversation_id"] = saved_id
    else:
        payload["conversation_id"] = conv_id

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
.chat-card{height:clamp(420px,calc(100dvh - 180px),820px);display:flex;flex-direction:column;min-height:0;padding:0;overflow:hidden}
.chat-heading{padding:12px 18px;border-bottom:1px solid var(--line)}
.chat-body{flex:1;min-height:0;overflow-y:auto;padding:16px 18px;overscroll-behavior:contain}
.composer{border-top:1px solid var(--line);padding:12px 18px;background:#fff}
.composer textarea{min-height:52px;max-height:150px}
.composer-row{display:flex;align-items:end;gap:12px;flex-wrap:wrap}
.persona-control{min-width:170px;max-width:230px;flex:1}
.persona-control label{margin:0 0 4px}
.composer-actions{margin-left:auto}
.secondary{margin-top:12px}
.completeness-note{margin:8px 0 0;font-size:13px;color:#784b00;background:#fff6e0;border:1px solid #f0d69a;border-radius:6px;padding:6px 10px}
.stored-citations{display:flex;flex-wrap:wrap;gap:4px;margin-top:8px}
.conversation-item{width:100%;text-align:left;border:1px solid var(--line);border-radius:8px;background:#fff;padding:8px 10px;margin:5px 0;cursor:pointer;font:inherit;color:inherit}
.conversation-item:hover{background:#f4f8ff}
.conversation-item.active{border-color:#9abbf0;background:#f0f6ff}
.conversation-item-meta{font-size:11px;color:var(--muted);margin-top:3px}
.conversation-item-preview{font-size:12px;color:#3c4c60;margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.answer-diagnostics{margin-top:8px;font-size:12px;color:var(--muted)}
.answer-diagnostics summary{font-weight:600;font-size:12px}
.answer-diagnostics pre{max-height:200px;margin:6px 0 0}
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
.claim-part{display:block;margin:0 0 .55em}
.claim-part:last-child{margin-bottom:0}
.impact-note{font-size:13px;color:var(--muted);margin:8px 0 0;line-height:1.5}
.answer-diagnostics{margin-top:8px;font-size:12px}
.answer-diagnostics summary{font-size:12px;font-weight:500;color:var(--muted)}
.answer-diagnostics pre{margin:6px 0 0;font-size:11px;max-height:220px}
.evidence-meta{margin:0 0 8px}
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
      <div class="chat-heading row" style="justify-content:space-between"><h2 style="margin:0">Conversation</h2><div class="row"><span id="restoringStatus" class="hint" role="status" aria-live="polite"></span><span id="outcome" class="badge neutral">Ready</span></div></div>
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
  <details class="card secondary" id="historySection">
    <summary>Earlier conversations for the selected view</summary>
    <p class="hint" id="historyScopeNote">History is shown only for the selected simulated view.</p>
    <p class="hint" id="conversationStatus">Loading saved conversations...</p>
    <div id="conversationList"></div>
    <p class="hint">History is scoped to this anonymous browser session and the currently selected simulated role. Conversations from other simulated roles are not listed or reopened here, and unsent new-question screens are not saved. Switching roles starts a fresh question for that view without deleting saved rows. This is not user authentication.</p>
  </details>
  <div class="grid secondary">
    <details class="card">
      <summary>How this answer was reached</summary>
      <p class="hint">Per-request diagnostics for one answer (latest live answer or last selected saved answer). Each answer bubble also keeps its own collapsible diagnostics.</p>
      <p class="hint">Request ID: <code id="requestId">-</code></p>
      <p class="hint" id="snapshotLine">No request yet.</p>
      <pre id="diagnostics">No diagnostics yet.</pre>
    </details>

    <details class="card">
      <summary>Aggregate demo metrics (this server instance, selected persona - not per-answer)</summary>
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

function readableUtcSeconds(value) {
  if (!value) return 'unknown time';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  const hh = d.getUTCHours() % 12 || 12;
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  const ss = String(d.getUTCSeconds()).padStart(2, '0');
  return hh + ':' + mm + ':' + ss + (d.getUTCHours() < 12 ? ' a.m.' : ' p.m.') + ' UTC on ' + d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
}

const PERSONA_LABELS = {
  on_call_engineer: 'On-call engineer',
  discover_only_engineer: 'Discover-only engineer',
  public: 'Public',
  security_reviewer: 'Security reviewer'
};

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
  currentRenderBasis = {};
  for (const key of Object.keys(citationRevisions)) delete citationRevisions[key];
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
  const meta = document.createElement('div');
  meta.className = 'hint evidence-meta';
  const revId = Object.prototype.hasOwnProperty.call(citationRevisions, label) ? citationRevisions[label] : null;
  meta.textContent = 'Source: ' + (cit.source_id || '') + ' · Version: ' + (cit.version_id || '') + ' · Span: ' + (cit.span_id || '') + (revId ? ' · Published revision: ' + revId : '');
  box.appendChild(meta);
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
let currentRenderBasis = {};
const citationRevisions = {};
let knownContext = {};
let activeConversationId = null;
let activePersona = $('demo_persona').value;
let listRequestSeq = 0;
let historyButtons = [];
let restoring = false;
const SESSION_KEY = 'incident-desk-demo-session-v1';
const LEGACY_HISTORY_KEY = 'incident-desk-demo-questions-v1';
const ACTIVE_KEY = 'incident-desk-demo-active-v1';

function rememberedActive(token) {
  try {
    const raw = localStorage.getItem(ACTIVE_KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw);
    return saved && saved.token === token ? saved : null;
  } catch (e) { return null; }
}

function rememberActiveConversation(conversationId, persona) {
  try {
    const token = sessionToken();
    if (!token || !conversationId) {
      localStorage.removeItem(ACTIVE_KEY);
      return;
    }
    localStorage.setItem(ACTIVE_KEY, JSON.stringify({token, conversation_id: conversationId, persona, saved_at: new Date().toISOString()}));
  } catch (e) {}
}

function sessionToken() {
  try {
    let token = localStorage.getItem(SESSION_KEY);
    if (!token || !/^[A-Za-z0-9_-]{24,128}$/.test(token)) {
      const bytes = new Uint8Array(32);
      crypto.getRandomValues(bytes);
      token = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
      localStorage.setItem(SESSION_KEY, token);
      localStorage.removeItem(LEGACY_HISTORY_KEY);
    }
    return token;
  } catch (e) { return null; }
}

function sessionHeaders() {
  const token = sessionToken();
  return token ? {'X-Demo-Session': token} : {};
}

function currentPersona() { return $('demo_persona').value; }

function citationButton(label, cit, number) {
  if (!cit.span_text) return null;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'citation-btn inline';
  btn.textContent = '[' + number + ']';
  btn.title = label;
  btn.setAttribute('aria-label', 'Inspect evidence ' + number + ': ' + label);
  btn.addEventListener('click', () => showCitation(label, cit));
  return btn;
}

function appendImpactNote(container, basis) {
  const noteText = basis && typeof basis.impact_note === 'string' ? basis.impact_note.trim() : '';
  if (!noteText) return;
  const note = document.createElement('p');
  note.className = 'impact-note';
  note.textContent = noteText;
  container.appendChild(note);
}

function renderClaimsInto(container, claims, fallbackContent, fallbackCitations) {
  let evidenceNumber = 0;
  const claimList = Array.isArray(claims) ? claims : [];
  const revId = currentRenderBasis && currentRenderBasis.revision_id ? currentRenderBasis.revision_id : null;
  if (claimList.length) {
    const answer = document.createElement('p');
    answer.className = 'answer-paragraph';
    for (const c of claimList) {
      const part = document.createElement('span');
      part.className = 'claim-part';
      const sentence = document.createElement('span');
      sentence.textContent = c.display_text || c.text || '';
      part.appendChild(sentence);
      const citations = c.citations || [];
      for (const cit of citations) {
        evidenceNumber += 1;
        const label = cit.source_id + '@' + cit.version_id + '#' + cit.span_id;
        citationRevisions[label] = revId;
        const btn = citationButton(label, cit, evidenceNumber);
        if (btn) part.appendChild(btn);
      }
      part.appendChild(document.createTextNode(' '));
      answer.appendChild(part);
    }
    container.appendChild(answer);
  } else if (fallbackContent) {
    const p = document.createElement('p');
    p.className = 'answer-paragraph';
    p.textContent = fallbackContent;
    container.appendChild(p);
    const cites = Array.isArray(fallbackCitations) ? fallbackCitations : [];
    if (cites.length) {
      const row = document.createElement('div');
      row.className = 'stored-citations';
      cites.forEach((cit, i) => {
        const label = cit.source_id + '@' + cit.version_id + '#' + cit.span_id;
        const btn = citationButton(label, cit, i + 1);
        if (btn) row.appendChild(btn);
      });
      container.appendChild(row);
    }
  }
  return evidenceNumber;
}

function setRestoringState(active, label) {
  restoring = Boolean(active);
  $('restoringStatus').textContent = restoring ? (label || 'Restoring...') : '';
  $('askBtn').disabled = restoring;
  $('chatBody').setAttribute('aria-busy', restoring ? 'true' : 'false');
}

function showConversations(items) {
  const root = $('conversationList');
  root.replaceChildren();
  historyButtons = [];
  const persona = currentPersona();
  if ($('historyScopeNote')) {
    $('historyScopeNote').textContent = 'History for selected view: ' + (PERSONA_LABELS[persona] || persona) + '. Only conversations saved under this simulated view in this browser session are listed; other views are not mixed in.';
  }
  const visible = (items || []).filter(item => item && item.conversation_id && Number(item.message_count || 0) > 0);
  if (!visible.length) {
    const empty = document.createElement('p');
    empty.className = 'hint';
    empty.textContent = 'No saved conversations for this selected view yet. A conversation appears here after a message is answered and saved.';
    root.appendChild(empty);
    $('conversationStatus').textContent = 'Unsent new-question screens are not saved. History is scoped to the selected simulated view.';
    return;
  }
  $('conversationStatus').textContent = 'Choose a conversation for this view to reopen its own messages, citations and diagnostics.';
  for (const item of visible) {
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('data-conversation-id', item.conversation_id);
    button.className = 'conversation-item' + (item.conversation_id === activeConversationId ? ' active' : '');
    const title = document.createElement('div');
    title.textContent = item.first_question;
    const meta = document.createElement('div');
    meta.className = 'conversation-item-meta';
    meta.textContent = (item.message_count || 0) + ' messages · ' + (item.pending_missing ? 'awaiting a detail · ' : '') + 'updated ' + readableUtcSeconds(item.updated_at) + ' · created ' + readableUtcSeconds(item.created_at);
    button.appendChild(title);
    button.appendChild(meta);
    if (item.preview) {
      const previewEl = document.createElement('div');
      previewEl.className = 'conversation-item-preview';
      previewEl.textContent = 'Latest: ' + item.preview;
      button.appendChild(previewEl);
    }
    button.addEventListener('click', () => reopenConversation(item.conversation_id));
    historyButtons.push({id: item.conversation_id, el: button});
    root.appendChild(button);
  }
}

async function refreshConversationList() {
  if (!sessionToken()) return;
  const persona = currentPersona();
  const gen = generation;
  const seq = ++listRequestSeq;
  try {
    const r = await fetch('/conversations?persona=' + encodeURIComponent(persona), {headers: sessionHeaders()});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const data = await r.json();
    if (gen !== generation || seq !== listRequestSeq || persona !== currentPersona()) return;
    showConversations(data.conversations || []);
  } catch (e) {
    if (gen === generation && seq === listRequestSeq && persona === currentPersona()) {
      $('conversationStatus').textContent = 'Saved conversations are unavailable right now; you can still ask a question.';
      $('conversationList').replaceChildren();
      historyButtons = [];
    }
  }
}

function startNewConversation(message) {
  setRestoringState(false);
  activeConversationId = null;
  activePersona = currentPersona();
  rememberActiveConversation(null, activePersona);
  pending = null;
  knownContext = {};
  for (const entry of historyButtons) {
    entry.el.className = 'conversation-item';
  }
  resetAnswer(message || 'Ask a question to see a short answer with precise, permitted citations.');
}

function messageDiagnosticsObject(msg) {
  const basis = (msg && msg.basis) || {};
  const rawDiag = (msg && msg.diagnostics && typeof msg.diagnostics === 'object') ? msg.diagnostics : {};
  const hasStoredDiag = Object.keys(rawDiag).length > 0;
  const out = {
    scope: 'per_answer_request',
    message_seq: msg && msg.seq != null ? msg.seq : null,
    request_id: rawDiag.request_id || null,
    duration_ms: rawDiag.duration_ms != null ? rawDiag.duration_ms : null,
    revision_id: rawDiag.revision_id != null ? rawDiag.revision_id : (basis.revision_id || null),
    stages: Array.isArray(rawDiag.stages) ? rawDiag.stages : [],
    visibility_note: rawDiag.visibility_note || 'Diagnostics are synthetic/access-filtered; raw question text is not logged.'
  };
  if (rawDiag.access) out.access = rawDiag.access;
  if (rawDiag.evidence_mode) out.evidence_mode = rawDiag.evidence_mode;
  if (!hasStoredDiag) {
    out.note = 'Stored per-request diagnostics were not recorded for this message; only its saved answer basis is shown.';
  }
  return out;
}

function appendMessageDiagnostics(bubble, msg) {
  const details = document.createElement('details');
  details.className = 'answer-diagnostics';
  const summary = document.createElement('summary');
  summary.textContent = 'Answer diagnostics (this response only)';
  const pre = document.createElement('pre');
  pre.textContent = JSON.stringify(messageDiagnosticsObject(msg), null, 2);
  details.appendChild(summary);
  details.appendChild(pre);
  bubble.appendChild(details);
}

function lastAssistantBasis(conversation) {
  const last = [...(conversation.messages || [])].reverse().find(m => m.role === 'assistant');
  return (last && last.basis) || {};
}

function renderStoredMessages(conversation) {
  currentRenderBasis = lastAssistantBasis(conversation);
  resetAnswer('Ask a question to see a short answer with precise, permitted citations.');
  const claimsRoot = $('claims');
  for (const msg of conversation.messages || []) {
    const bubble = document.createElement('div');
    bubble.className = 'chat-message ' + (msg.role === 'user' ? 'user' : 'assistant');
    if (msg.role === 'user') {
      bubble.textContent = msg.content;
    } else {
      currentRenderBasis = msg.basis || {};
      renderClaimsInto(bubble, msg.claims, msg.content, msg.citations);
      appendImpactNote(bubble, msg.basis);
      const note = document.createElement('div');
      note.className = 'hint';
      note.textContent = msg.complete ? 'Complete answer · ' : 'Incomplete or needs clarification · ';
      note.textContent += OUTCOME_LABELS[msg.outcome] || 'Could not answer';
      bubble.appendChild(note);
      appendMessageDiagnostics(bubble, msg);
    }
    claimsRoot.appendChild(bubble);
  }
  $('answerEmpty').style.display = 'none';
  const lastAssistant = [...(conversation.messages || [])].reverse().find(m => m.role === 'assistant');
  if (lastAssistant) {
    setBadge(OUTCOME_LABELS[lastAssistant.outcome] || 'Could not answer', outcomeClass(lastAssistant.outcome, 200));
    const basis = lastAssistant.basis || {};
    $('snapshotLine').textContent = basis.revision_id
      ? 'Evidence: published revision ' + basis.revision_id + (basis.as_known_at ? ', as known at ' + readableUtc(basis.as_known_at) : '')
      : 'Saved answer';
    $('diagnostics').textContent = JSON.stringify(Object.assign({conversation_id: conversation.conversation_id, basis: basis}, messageDiagnosticsObject(lastAssistant)), null, 2);
  }
  pending = conversation.pending_question ? {question: conversation.pending_question, missing: conversation.pending_missing} : null;
  knownContext = conversation.context || {};
  $('chatBody').scrollTop = $('chatBody').scrollHeight;
}

async function reopenConversation(conversationId) {
  invalidateConversation();
  const gen = generation;
  const persona = currentPersona();
  const controller = new AbortController();
  activeRequest = controller;
  activeConversationId = null;
  rememberActiveConversation(null, persona);
  resetAnswer('Loading saved conversation...');
  setRestoringState(true, 'Opening saved conversation...');
  setBadge('Loading...', 'neutral');
  try {
    const r = await fetch('/conversations/' + encodeURIComponent(conversationId) + '?persona=' + encodeURIComponent(persona), {headers: sessionHeaders(), signal: controller.signal});
    if (gen !== generation || persona !== currentPersona()) return;
    if (!r.ok) {
      startNewConversation('This conversation is not available for the selected view. Ask a new question or choose another saved conversation.');
      await refreshConversationList();
      return;
    }
    const conversation = await r.json();
    if (gen !== generation || persona !== currentPersona()) return;
    if (conversation.conversation_id !== conversationId || conversation.persona !== persona) {
      startNewConversation('This conversation is not available for the selected view. Ask a new question or choose another saved conversation.');
      await refreshConversationList();
      return;
    }
    activeConversationId = conversation.conversation_id;
    activePersona = persona;
    rememberActiveConversation(activeConversationId, persona);
    renderStoredMessages(conversation);
    await refreshConversationList();
  } catch (e) {
    if (gen !== generation || persona !== currentPersona() || e.name === 'AbortError') return;
    startNewConversation('Ask a question to see a short answer with precise, permitted citations.');
    $('conversationStatus').textContent = 'Could not reopen that saved conversation right now.';
  } finally {
    if (gen === generation && persona === currentPersona()) {
      if (activeRequest === controller) activeRequest = null;
      setRestoringState(false);
    }
  }
}

function render(data, status) {
  const claims = data.claims || [];
  $('answerEmpty').style.display = 'none';
  setBadge(OUTCOME_LABELS[data.outcome] || 'Could not answer', outcomeClass(data.outcome, status));
  $('requestId').textContent = data.request_id || '-';
  const basis = data.basis || {};
  const view = basis.time_view;
  $('snapshotLine').textContent = view === 'latest_available'
    ? 'Evidence: latest published revision ' + (basis.revision_id || '?')
    : (basis.as_known_at
      ? 'Evidence as known at ' + readableUtc(basis.as_known_at)
      : 'Evidence: latest published revision ' + (basis.revision_id || '?'));

  const claimsRoot = $('claims');
  const assistant = document.createElement('div');
  assistant.className = 'chat-message assistant';
  currentRenderBasis = basis;
  renderClaimsInto(assistant, claims, '', []);
  appendImpactNote(assistant, basis);

  const claimTexts = new Set((claims || []).map(c => (c.display_text || c.text || '').trim()).filter(Boolean));
  if (!data.complete && !((data.unresolved || []).length) && data.outcome !== 'ANSWERED') {
    const note = document.createElement('div');
    note.className = 'completeness-note';
    note.textContent = 'The permitted evidence does not establish every part of this question.';
    assistant.appendChild(note);
  }
  if (data.safe_next_step && !data.complete && !claimTexts.has((data.safe_next_step || '').trim())) {
    const note = document.createElement('div');
    note.className = 'completeness-note';
    note.textContent = data.safe_next_step;
    assistant.appendChild(note);
  }
  if (data.conversation_warning) {
    const note = document.createElement('div');
    note.className = 'completeness-note';
    note.textContent = data.conversation_warning;
    assistant.appendChild(note);
  }

  const unresolvedItems = (data.unresolved || []).filter(item => {
    const reason = (item.reason || '').trim();
    return reason && !claimTexts.has(reason) && reason !== (data.safe_next_step || '').trim();
  });
  const unresolvedRoot = document.createElement('div');
  if (unresolvedItems.length) {
    const heading = document.createElement('h3');
    heading.style.fontSize = '13px';
    heading.textContent = 'To finish your question:';
    unresolvedRoot.appendChild(heading);
    const list = document.createElement('ul');
    list.style.margin = '4px 0 0';
    list.style.paddingLeft = '18px';
    for (const item of unresolvedItems) {
      const li = document.createElement('li');
      li.textContent = item.reason || 'Please add the missing detail.';
      list.appendChild(li);
    }
    unresolvedRoot.appendChild(list);
  }
  assistant.appendChild(unresolvedRoot);
  appendMessageDiagnostics(assistant, {diagnostics: data.diagnostics || {}, basis: basis});
  claimsRoot.appendChild(assistant);
  $('chatBody').scrollTop = $('chatBody').scrollHeight;

  $('diagnostics').textContent = JSON.stringify({
    scope: 'per_answer_request',
    request_id: data.request_id,
    basis: basis,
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
  title.textContent = status === 422 ? 'Please fix the time format' : 'Something went wrong';
  err.appendChild(title);

  const message = document.createElement('div');
  if (data && data.error === 'invalid_timestamp') {
    message.textContent = data.detail || 'Please include a timezone such as Z or +00:00 (for example 2026-03-01T02:14:00Z). I will not assume a timezone.';
  } else if (data && data.outcome === 'UNAVAILABLE') {
    const reason = data.unresolved && data.unresolved[0] && data.unresolved[0].reason;
    message.textContent = reason || data.safe_next_step || 'The evidence source is temporarily unavailable. Please try again shortly.';
  } else {
    message.textContent = 'Could not check the evidence right now. Please try again.';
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

let generation = 0;
let activeRequest = null;
function invalidateConversation() {
  generation++;
  listRequestSeq++;
  if (activeRequest) activeRequest.abort();
  activeRequest = null;
  setRestoringState(false);
  $('askBtn').disabled = false;
  $('askBtn').textContent = 'Send';
  pending = null;
  knownContext = {};
  clearCitation();
}

async function ask() {
  const btn = $('askBtn');
  if (btn.disabled || restoring) return;
  const message = $('question').value.trim();
  if (!message) { $('question').focus(); return; }
  const pendingAtSend = pending;
  const activeQuestion = pendingAtSend ? pendingAtSend.question : message;
  const generationAtSend = generation;
  const controller = new AbortController();
  activeRequest = controller;
  const personaAtSend = currentPersona();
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
    conversation_id: activeConversationId,
    demo_persona: personaAtSend
  };
  if (!activeConversationId) {
    body.conversation_context = knownContext;
    body.pending_question = pendingAtSend ? activeQuestion : null;
    body.pending_missing = pendingAtSend ? pendingAtSend.missing : null;
  }
  try {
    const r = await fetch('/ask', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', ...sessionHeaders()},
      body: JSON.stringify(body),
      signal: controller.signal
    });
    let data = null;
    try { data = await r.json(); } catch (e) { data = {error: 'invalid_response'}; }
    if (generationAtSend !== generation || personaAtSend !== currentPersona()) return;
    if (!r.ok) {
      renderError(r.status, data);
    } else {
      activeConversationId = data.conversation_id || null;
      activePersona = personaAtSend;
      rememberActiveConversation(activeConversationId, activePersona);
      knownContext = data.conversation_context || knownContext;
      const missing = (data.unresolved || []).find(x => x.missing);
      pending = missing ? {question: activeQuestion, missing: missing.missing} : null;
      render(data, r.status);
      refreshConversationList();
    }
  } catch (e) {
    if (generationAtSend === generation && personaAtSend === currentPersona() && e.name !== 'AbortError') {
      renderError(0, {error: 'network_error', detail: 'Could not reach the evidence service.'});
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

$('askBtn').addEventListener('click', ask);
$('question').addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); if (!$('askBtn').disabled) ask(); }
});
$('newBtn').addEventListener('click', () => {
  invalidateConversation();
  startNewConversation('New question for the selected view. Unsent screens are not saved to history.');
  refreshConversationList();
  $('question').focus();
});
$('demo_persona').addEventListener('change', () => {
  invalidateConversation();
  const persona = currentPersona();
  startNewConversation('View changed to ' + (PERSONA_LABELS[persona] || persona) + '. Previous messages, citations and diagnostics were cleared.');
  $('conversationList').replaceChildren();
  historyButtons = [];
  $('conversationStatus').textContent = 'Loading saved conversations for ' + (PERSONA_LABELS[persona] || persona) + '...';
  loadMetrics();
  refreshConversationList();
});

async function initConversation() {
  const token = sessionToken();
  if (!token) {
    startNewConversation();
    return;
  }
  const persona = currentPersona();
  const gen = generation;
  setRestoringState(true, 'Loading saved conversations...');
  $('conversationStatus').textContent = 'Loading saved conversations for the selected view...';
  try {
    const r = await fetch('/conversations?persona=' + encodeURIComponent(persona), {headers: sessionHeaders()});
    if (gen !== generation || persona !== currentPersona()) return;
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const data = await r.json();
    if (gen !== generation || persona !== currentPersona()) return;
    const items = data.conversations || [];
    showConversations(items);
    const saved = rememberedActive(token);
    const target = saved && (!saved.persona || saved.persona === persona)
      ? items.find(i => i.conversation_id === saved.conversation_id && Number(i.message_count || 0) > 0)
      : null;
    if (target) {
      await reopenConversation(target.conversation_id);
    } else {
      startNewConversation(saved ? 'The previously active conversation is no longer available for this view; starting a new question.' : undefined);
    }
  } catch (e) {
    if (gen !== generation || persona !== currentPersona()) return;
    $('conversationStatus').textContent = 'Saved conversations are unavailable right now; you can still ask a question.';
    startNewConversation('Saved history could not be loaded. You can ask a new question without saved history.');
  }
}
initConversation();
loadMetrics();
</script></body></html>"""

DASHBOARD_HTML = """<!doctype html><html><head><meta charset='utf-8'><title>Dashboard</title></head>
<body><p>Dashboard is integrated into <a href='/'>/</a> (same visibility policy).</p></body></html>"""
