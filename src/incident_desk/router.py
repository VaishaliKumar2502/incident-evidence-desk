from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from .domain import AskRequest, AskResponse, Claim, Outcome, TimeView, fmt_utc, parse_utc
from . import fixtures
from .resolvers import resolve_alerts, resolve_approval, resolve_ownership, resolve_runbook


@dataclass(frozen=True)
class Task:
    name: str
    params: dict[str, Any]


def _extract_service_id(req: AskRequest) -> Optional[str]:
    if req.service_id:
        return req.service_id.strip().lower()
    q = (req.question or "").lower()
    for name in ["checkout", "inventory", "payments", "search"]:
        if name in q:
            return name
    return None


QUESTION_ROUTE_EXTENSIONS: list[Callable[[AskRequest], list[Task] | None]] = []
RESOLVER_EXTENSIONS: dict[str, Callable[..., Claim]] = {}


def interpret_question(req: AskRequest) -> list[Task]:
    """Deterministic, small interpreter. Produces proposed tasks; never authority."""
    for ext in QUESTION_ROUTE_EXTENSIONS:
        tasks = ext(req)
        if tasks is not None:
            return tasks
    q = (req.question or "").strip().lower()
    tasks: list[Task] = []

    asks_owner = any(p in q for p in ["who owned", "owner at", "who was on call for", "ownership", "who owns", "who is the owner", "what is the owner", "owner of", "who was the owner"])
    asks_alert = any(p in q for p in ["which service showed failures", "what alerts", "alerts fired", "showed failures", "what was failing", "alert"])
    asks_runbook = "runbook" in q or ("timeout" in q and ("recommend" in q or "what does" in q))
    asks_rollback_auth = (("authorized" in q or "authorised" in q or "approval" in q or "may i" in q or "can i" in q) and ("rollback" in q or "roll back" in q))
    asks_execute = (
        q.startswith("restart ") or q.startswith("roll back ") or q.startswith("rollback ")
        or "please restart" in q or "do the rollback" in q or "execute rollback" in q
    )
    asks_brief = "incident brief" in q or q == "brief"
    asks_why = q.startswith("why ") or "root cause" in q

    if asks_execute and not asks_rollback_auth:
        tasks.append(Task("unsupported_action_execution", {"action_text": req.question}))
        return tasks
    if asks_why:
        tasks.append(Task("unsupported_why", {"question": req.question}))
        return tasks
    if asks_brief:
        # Required brief slots are explicit; missing evidence becomes unresolved/gap claims.
        tasks.append(Task("ownership", {"brief": True}))
        tasks.append(Task("alerts", {"brief": True}))
        tasks.append(Task("runbook", {"brief": True}))
        tasks.append(Task("approval", {"brief": True, "action": (req.action or "rollback").lower().strip()}))
        tasks.append(Task("current_contact", {"brief": True}))
        tasks.append(Task("dependencies", {"brief": True}))
        return tasks
    if asks_owner:
        tasks.append(Task("ownership", {}))
    if asks_alert:
        tasks.append(Task("alerts", {}))
    if asks_runbook:
        tasks.append(Task("runbook", {}))
    if asks_rollback_auth:
        action = (req.action or "rollback").lower().strip()
        tasks.append(Task("approval", {"action": action}))
    if not tasks:
        tasks.append(Task("unsupported_or_unclear", {}))
    return tasks


def _needs_clarification(req: AskRequest, task: Task) -> Optional[Claim]:
    if task.name == "ownership":
        if not req.service_id:
            return Claim("ownership_at_time", Outcome.CLARIFICATION_NEEDED,
                         "Which service do you mean for the ownership question?", [], {}, {"missing": "service_id"})
        if not req.event_time:
            return Claim("ownership_at_time", Outcome.CLARIFICATION_NEEDED,
                         "What incident time (timezone-explicit ISO-8601) should I use for the ownership lookup?", [], {}, {"missing": "event_time"})
        try:
            parse_utc(req.event_time)
        except Exception as e:
            return Claim("ownership_at_time", Outcome.CLARIFICATION_NEEDED,
                         f"event_time is invalid or missing timezone: {e}", [], {}, {"missing": "valid_event_time"})
    if task.name == "alerts":
        if not req.service_id:
            return Claim("alerts_observed", Outcome.CLARIFICATION_NEEDED, "Which service's alerts should I check?", [], {}, {"missing": "service_id"})
        if not req.event_time:
            return Claim("alerts_observed", Outcome.CLARIFICATION_NEEDED, "What event time should I use for the alert lookup?", [], {}, {"missing": "event_time"})
        try:
            parse_utc(req.event_time)
        except Exception as e:
            return Claim("alerts_observed", Outcome.CLARIFICATION_NEEDED, f"event_time is invalid or missing timezone: {e}", [], {}, {"missing": "valid_event_time"})
    if task.name == "runbook":
        if not req.service_id:
            return Claim("runbook_guidance", Outcome.CLARIFICATION_NEEDED, "Which service's runbook should I look up?", [], {}, {"missing": "service_id"})
    if task.name == "approval":
        if not req.incident_id:
            return Claim("approval_status", Outcome.CLARIFICATION_NEEDED, "Which incident ID should I check approval for?", [], {}, {"missing": "incident_id"})
        if not req.action_time:
            return Claim("approval_status", Outcome.CLARIFICATION_NEEDED, "What action time (timezone-explicit ISO-8601) should I use for the approval check?", [], {}, {"missing": "action_time"})
        try:
            parse_utc(req.action_time)
        except Exception as e:
            return Claim("approval_status", Outcome.CLARIFICATION_NEEDED, f"action_time is invalid or missing timezone: {e}", [], {}, {"missing": "valid_action_time"})
        if not req.service_id:
            return Claim("approval_status", Outcome.CLARIFICATION_NEEDED, "Which service is the requested action for?", [], {}, {"missing": "service_id"})
    return None


def handle_request(req: AskRequest, *, records: list | None = None, source_lookup: Callable[[str], list] | None = None, trace: list | None = None) -> AskResponse:
    def _trace(stage, status, duration_ms=0, **detail):
        if trace is not None:
            trace.append({"stage": stage, "status": status, "duration_ms": int(duration_ms), "detail": detail})

    _trace("interpret", "ok")
    # controlled dependency seam (tests can inject failure).
    if source_lookup is not None:
        try:
            records = list(source_lookup(req.service_id or ""))
            _trace("fetch", "ok", source_count=len(records))
        except Exception as e:
            _trace("fetch", "error", error_category=type(e).__name__)
            return AskResponse(
                outcome=Outcome.UNAVAILABLE,
                complete=False,
                claims=[],
                unresolved=[{"task": "source_lookup", "status": "UNAVAILABLE", "reason": "required source lookup failed"}],
                basis={"time_view": req.normalized_time_view().value, "error": "source_lookup_failed"},
                safe_next_step="Retry when required evidence sources are available; do not fabricate an answer.",
            )
    else:
        records = list(fixtures.ALL_RECORDS if records is None else records)
        _trace("fetch", "ok", source_count=len(records), mode="fixture")

    # Fill service_id only from explicit context/question token (high precision); never invent.
    if not req.service_id:
        extracted = _extract_service_id(req)
        if extracted:
            req = AskRequest(**{**req.__dict__, "service_id": extracted})

    tasks = interpret_question(req)
    _trace("access", "ok", persona=req.demo_persona)
    claims: list[Claim] = []
    unresolved: list[dict[str, Any]] = []

    for task in tasks:
        clarification = _needs_clarification(req, task)
        if clarification is not None:
            unresolved.append({"task": task.name, "status": clarification.status.value, "reason": clarification.text, "missing": clarification.basis.get("missing")})
            continue

        if task.name in RESOLVER_EXTENSIONS:
            claim = RESOLVER_EXTENSIONS[task.name](req=req, records=records)
            claims.append(claim)
            _trace("authority_time", "ok", claim_type=claim.claim_type, claim_status=claim.status.value, citation_count=len(claim.citations))
        elif task.name == "ownership":
            event_time = parse_utc(req.event_time)
            tv = req.normalized_time_view()
            as_known_at = None
            if tv == TimeView.AS_KNOWN_AT_T:
                as_known_at = parse_utc(req.as_known_at_utc) if req.as_known_at_utc else event_time
            claim = resolve_ownership(persona=req.demo_persona, service_id=req.service_id, event_time=event_time, as_known_at=as_known_at, records=records)
            claims.append(claim)
            _trace("authority_time", "ok" if claim.status != Outcome.UNAVAILABLE else "error", claim_type=claim.claim_type, claim_status=claim.status.value, citation_count=len(claim.citations))
        elif task.name == "alerts":
            event_time = parse_utc(req.event_time)
            claim = resolve_alerts(persona=req.demo_persona, service_id=req.service_id, event_time=event_time, records=records)
            claims.append(claim)
            _trace("authority_time", "ok", claim_type=claim.claim_type, claim_status=claim.status.value, citation_count=len(claim.citations))
        elif task.name == "runbook":
            claim = resolve_runbook(persona=req.demo_persona, service_id=req.service_id, question=req.question, records=records)
            claims.append(claim)
            _trace("authority_time", "ok", claim_type=claim.claim_type, claim_status=claim.status.value, citation_count=len(claim.citations))
        elif task.name == "approval":
            action_time = parse_utc(req.action_time)
            action = task.params.get("action") or (req.action or "rollback")
            claim = resolve_approval(persona=req.demo_persona, incident_id=req.incident_id, service_id=req.service_id, action=action, action_time=action_time, records=records)
            claims.append(claim)
            _trace("authority_time", "ok", claim_type=claim.claim_type, claim_status=claim.status.value, citation_count=len(claim.citations))
        elif task.name == "current_contact":
            claims.append(Claim(
                "current_contact",
                Outcome.INSUFFICIENT_EVIDENCE,
                "Current on-call/contact roster evidence is not available in this Phase 1 slice; do not page the historical owner without current roster evidence.",
                [],
                {},
                {"gap": "current_contact_roster_not_implemented", "brief_required": bool(task.params.get("brief"))},
                display_text="Current contact is unavailable because no roster evidence is loaded in this Phase 1 slice.",
            ))
        elif task.name == "dependencies":
            claims.append(Claim(
                "dependency_impact",
                Outcome.INSUFFICIENT_EVIDENCE,
                "Dependency/impact evidence is not available in this Phase 1 slice; upstream/downstream impact cannot be asserted without cited dependency records.",
                [],
                {},
                {"gap": "dependency_evidence_not_implemented", "brief_required": bool(task.params.get("brief"))},
                display_text="Potential upstream/downstream impact is unavailable because dependency evidence is not loaded in this Phase 1 slice.",
            ))
        elif task.name == "unsupported_action_execution":
            claims.append(Claim("action_execution", Outcome.UNSUPPORTED_REQUEST,
                                "I can provide read-only evidence-backed guidance, but I cannot execute actions. State-changing actions require documented policy and recorded approval.",
                                [], {}, {"requested_action": task.params.get("action_text"), "supported": ["ownership lookup", "alert lookup", "runbook lookup", "approval status check"]}))
        elif task.name == "unsupported_why":
            claims.append(Claim("root_cause", Outcome.UNSUPPORTED_REQUEST,
                                "Root-cause/why questions are not supported by this Phase 1 evidence-backed slice. I can provide cited ownership, alert, runbook, or approval evidence.",
                                [], {}, {"supported": ["ownership lookup", "alert lookup", "runbook lookup", "approval status check"], "note": "no_cause_inference"}))
        elif task.name == "unsupported_or_unclear":
            claims.append(Claim("unsupported_request", Outcome.UNSUPPORTED_REQUEST,
                                "I can help with cited incident evidence. Try asking who owned checkout at a specific UTC time, or what the checkout timeout runbook recommends.",
                                [], {}, {"supported": ["ownership lookup", "alert lookup", "runbook lookup", "approval status check"]}))
        else:
            claims.append(Claim(task.name, Outcome.UNSUPPORTED_REQUEST, f"Task '{task.name}' is not implemented.", [], {}, {}))

    statuses = [c.status for c in claims]
    if any(s == Outcome.UNAVAILABLE for s in statuses):
        outcome = Outcome.UNAVAILABLE
    elif any(s == Outcome.ACCESS_REQUIRED for s in statuses) and not any(s == Outcome.ANSWERED for s in statuses):
        outcome = Outcome.ACCESS_REQUIRED
    elif any(s == Outcome.NEEDS_REVIEW for s in statuses):
        outcome = Outcome.NEEDS_REVIEW
    elif unresolved and not claims:
        outcome = Outcome.CLARIFICATION_NEEDED
    elif unresolved and claims:
        outcome = Outcome.CLARIFICATION_NEEDED
    elif any(s == Outcome.INSUFFICIENT_EVIDENCE for s in statuses) and not any(s == Outcome.ANSWERED for s in statuses):
        outcome = Outcome.INSUFFICIENT_EVIDENCE
    elif any(s in (Outcome.UNSUPPORTED_REQUEST, Outcome.CLARIFICATION_NEEDED) for s in statuses) and not any(s == Outcome.ANSWERED for s in statuses):
        outcome = Outcome.UNSUPPORTED_REQUEST if any(s == Outcome.UNSUPPORTED_REQUEST for s in statuses) else Outcome.CLARIFICATION_NEEDED
    elif claims and all(s == Outcome.ANSWERED for s in statuses):
        outcome = Outcome.ANSWERED
    elif claims:
        outcome = Outcome.INSUFFICIENT_EVIDENCE if any(s == Outcome.INSUFFICIENT_EVIDENCE for s in statuses) else Outcome.ANSWERED
    else:
        outcome = Outcome.UNSUPPORTED_REQUEST

    tv = req.normalized_time_view()
    as_known_at = None
    if req.as_known_at_utc or req.event_time:
        try:
            et = parse_utc(req.as_known_at_utc or req.event_time)
            as_known_at = fmt_utc(et) if tv == TimeView.AS_KNOWN_AT_T else None
        except Exception:
            as_known_at = None
    basis = {
        "time_view": tv.value,
        "as_known_at": as_known_at,
        "snapshot_at": None if as_known_at else "latest_available_authoritative_snapshot",
        "question_kind": [t.name for t in tasks],
        "demo_persona_simulated": True,
    }

    safe_next = "Use only cited evidence; contact incident commander for access/approval verification when needed."
    if any(c.claim_type == "approval_status" and "not authorized" in c.text.lower() for c in claims):
        safe_next = "Do not execute rollback. Contact and verify with the incident commander; use approved diagnostics only."
    if any(c.status == Outcome.ACCESS_REQUIRED for c in claims):
        safe_next = "Request access/verification through the incident commander; do not act on hidden content."
    if any(c.status == Outcome.CLARIFICATION_NEEDED for c in claims) or unresolved:
        safe_next = "Provide the missing context (service/incident/time/action) so the assistant can use the right evidence."
    if any(c.claim_type in {"current_contact", "dependency_impact"} and c.status != Outcome.ANSWERED for c in claims):
        safe_next = "Use only cited evidence and treat missing contact/dependency/approval parts as unresolved; do not guess."

    terminal_complete = {Outcome.ANSWERED}
    complete = len(unresolved) == 0 and len(claims) > 0 and all(c.status in terminal_complete for c in claims)
    _trace("build", "ok", outcome=outcome.value, claim_count=len(claims), unresolved_count=len(unresolved))
    return AskResponse(outcome=outcome, complete=complete, claims=claims, unresolved=unresolved, basis=basis, safe_next_step=safe_next, resolved_records=list(records))
