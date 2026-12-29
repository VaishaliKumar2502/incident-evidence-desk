"""Conservative context extraction for the small, fictional incident corpus.

Unrecognised or ambiguous fields remain absent so the evidence router can ask for
clarification. This is intentionally not a general natural-language date parser.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .domain import fmt_utc, parse_utc

SERVICES = frozenset({
    "checkout", "payments", "orders", "inventory", "notifications",
    "auth", "catalog", "shipping",
})
MONTHS = {name.lower(): index for index, name in enumerate((
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
), 1)}
ISO_TIME = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})\b", re.I)
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DATE = re.compile(r"\b(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(\d{4})\b", re.I)
CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})\s*(a\.?m\.?|p\.?m\.?)?\s*UTC\b", re.I)
INCIDENT = re.compile(r"\bINC-\d+\b", re.I)


def _times(text: str) -> list[str]:
    found: list[tuple[int, str]] = []
    covered = [m.span() for m in ISO_TIME.finditer(text)]
    for match in ISO_TIME.finditer(text):
        try:
            found.append((match.start(), fmt_utc(parse_utc(match.group()))))
        except ValueError:
            pass
    dates = {(int(m[3]), MONTHS[m[2].lower()], int(m[1])) for m in DATE.finditer(text)}
    for m in ISO_DATE.finditer(text):
        if any(start <= m.start() < end for start, end in covered):
            continue
        dates.add((int(m[1]), int(m[2]), int(m[3])))
    if len(dates) == 1:
        year, month, day = next(iter(dates))
        for match in CLOCK.finditer(text):
            if any(start <= match.start() < end for start, end in covered):
                continue
            hour, minute = int(match[1]), int(match[2])
            period = (match[3] or "").lower().replace(".", "")
            if period:
                if not 1 <= hour <= 12:
                    continue
                hour = hour % 12 + (12 if period == "pm" else 0)
            try:
                instant = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
            except ValueError:
                continue
            found.append((match.start(), fmt_utc(instant)))
    return [value for _, value in sorted(found)]


UNKNOWN_REPLY = re.compile(
    r"\b(i\s+don'?t\s+know|dont\s+know|do\s+not\s+know|i'?m\s+not\s+sure|not\s+sure|"
    r"i\s+don'?t\s+have\s+(that|this|it|the\s+information)|dont\s+have\s+(that|this|it|the\s+information)|"
    r"no\s+idea|unknown|can\s+you\s+check(\s+it)?|you\s+check|please\s+check)\b", re.I)
LATEST_WORD = r"(?:latest|last|most\s+recent)"
LATEST_OBJECT = re.compile(
    rf"\b{LATEST_WORD}\b(?:\s+(?:available|published|recorded|ownership|owner|approval|registry)){{0,4}}"
    r"\s+(?:record|records|owner|ownership|state|evidence|status|entry|row|version|one|available|published)\b",
    re.I,
)
LATEST_REQUEST = re.compile(
    rf"\b(?:check|checking|use|using|look\s*up|show|tell|give|base[ds]?|go\s+with|pick|answer|take|find)\b"
    rf"[^.!?;,]{{0,45}}\b{LATEST_WORD}\b",
    re.I,
)
LATEST_BARE = re.compile(
    rf"^\s*(?:just\s+|please\s+)*(?:the\s+)?{LATEST_WORD}(?:\s+(?:record|owner|one|available|published))?[.!?]*\s*$",
    re.I,
)
LATEST_SHORT_ACCEPT = re.compile(
    r"^\s*(?:yes|yeah|yep|sure|ok(?:ay)?|please\s+do|go\s+ahead|do\s+it)(?:[,\s]+please)?[.!?]*\s*$",
    re.I,
)
LATEST_CLAUSE_BOUNDARY = re.compile(r"[,;.!?]|\bbut\b", re.I)
LATEST_NEGATED = re.compile(r"\b(?:not|never|don'?t|do\s+not|without|instead\s+of|avoid)\b", re.I)
LATEST_DECLINE = re.compile(r"\b(no\b|nope\b|not now\b|i'?ll provide|i will provide|let me provide)\b", re.I)


def is_unknown_reply(question: str) -> bool:
    text = (question or "").strip()
    return bool(text and UNKNOWN_REPLY.search(text))


def _latest_term_is_negated(text: str, position: int) -> bool:
    clause_start = 0
    for boundary in LATEST_CLAUSE_BOUNDARY.finditer(text, 0, position):
        clause_start = boundary.end()
    return bool(LATEST_NEGATED.search(text[clause_start:position]))


def _has_unnegated_latest_signal(text: str) -> bool:
    for pattern in (LATEST_OBJECT, LATEST_REQUEST):
        for match in pattern.finditer(text):
            term = re.search(LATEST_WORD, match.group(0), re.I)
            if term is not None and not _latest_term_is_negated(text, match.start() + term.start()):
                return True
    return False


def is_latest_accept(question: str) -> bool:
    text = (question or "").strip()
    if not text or _times(text):
        return False
    if LATEST_SHORT_ACCEPT.search(text) or LATEST_BARE.search(text):
        return True
    return _has_unnegated_latest_signal(text)


def is_latest_decline(question: str) -> bool:
    text = (question or "").strip()
    return bool(text and LATEST_DECLINE.search(text) and not _times(text))


def is_repeat_without_time(question: str, pending_question: str | None, pending_missing: str | None) -> bool:
    if not pending_question or pending_missing not in {"event_time", "action_time"}:
        return False
    text = (question or "").strip().lower()
    pending = pending_question.strip().lower()
    if not text:
        return False
    if _times(question):
        return False
    if text == pending:
        return True
    # Same question restated without providing a time.
    return text.rstrip("?.! ") == pending.rstrip("?.! ")


QUESTION_INTENT = re.compile(
    r"\b(what|who|which|when|why|how|may i|can i|should i|do i|is there|are there|"
    r"show|summarize|summary|recommend|runbook|rollback|roll back|failed|owner|owned|approve|"
    r"authorized|authorised|status|contact|page|depend|upstream|downstream|diagnostic)\b", re.I)


def _looks_like_time_only_reply(question: str, times: list[str]) -> bool:
    text = question or ""
    # If it looks like a new full question, don't treat as bare time reply.
    if "?" in text and len(text.strip()) > 60:
        return False
    stripped = text.lower()
    for m in ISO_TIME.finditer(text):
        stripped = stripped.replace(m.group(0).lower(), " ")
    stripped = DATE.sub(" ", stripped)
    stripped = ISO_DATE.sub(" ", stripped)
    stripped = CLOCK.sub(" ", stripped)
    stripped = re.sub(r"\b(at|on|utc|time|the|it|was|is|please|use|try|around)\b", " ", stripped)
    stripped = re.sub(r"[^a-z0-9]+", " ", stripped).strip()
    # A bare time reply has little/no remaining intent.
    return len(stripped.split()) <= 4 and not QUESTION_INTENT.search(stripped)


def is_clarification_reply(question: str, pending_question: str | None, pending_missing: str | None) -> bool:
    if not pending_question or not pending_missing:
        return False
    text = (question or "").strip()
    if not text:
        return False
    if pending_missing in {"event_time", "action_time"} and is_latest_accept(text):
        return True
    if is_unknown_reply(text) or is_repeat_without_time(text, pending_question, pending_missing):
        return True
    if pending_missing in {"event_time", "action_time"}:
        if is_latest_decline(text):
            return True
        times = _times(text)
        if times:
            return _looks_like_time_only_reply(text, times)
        return False
    if pending_missing == "service_id":
        services = {name for name in SERVICES if re.search(r"\b" + name + r"\b", text, re.I)}
        return len(services) == 1 and not QUESTION_INTENT.search(text)
    if pending_missing == "incident_id":
        incidents = {m.group().upper() for m in INCIDENT.finditer(text)}
        if len(incidents) == 1 and not QUESTION_INTENT.search(text):
            return True
        # Unknown replies or partial hints (service/time/symptom) without a new incident question
        # should continue the pending incident clarification.
        if incidents:
            return False
        if is_unknown_reply(text):
            return True
        has_service = any(re.search(r"\b" + name + r"\b", text, re.I) for name in SERVICES)
        has_time = bool(_times(text))
        has_hint = has_service or has_time or bool(re.search(r"\b(alert|alarm|error|timeout|latency|failure|symptom|started|around)\b", text, re.I))
        if has_hint and not QUESTION_INTENT.search(text):
            return True
        # Short non-question replies are likely attempts to answer the clarification.
        return len(text.split()) <= 8 and "?" not in text
    return False


def infer_context(question: str, prior: dict[str, str] | None = None, *,
                  pending_question: str | None = None, pending_missing: str | None = None) -> dict[str, str]:
    """Return user-supplied context; only service and incident carry to a new question."""
    active = pending_question or question
    context = {key: value for key, value in (prior or {}).items()
               if key in {"service_id", "incident_id"} and isinstance(value, str)}
    text = active + (" " + question if pending_question else "")
    services = {name for name in SERVICES if re.search(r"\b" + name + r"\b", text, re.I)}
    incidents = {m.group().upper() for m in INCIDENT.finditer(text)}
    if len(services) == 1:
        context["service_id"] = next(iter(services))
    elif len(services) > 1:
        context.pop("service_id", None)
    if pending_missing == "service_id" and pending_question:
        reply_services = {name for name in SERVICES if re.search(r"\b" + name + r"\b", question, re.I)}
        if len(reply_services) == 1:
            context["service_id"] = next(iter(reply_services))
    if len(incidents) == 1:
        context["incident_id"] = next(iter(incidents))
    elif len(incidents) > 1:
        context.pop("incident_id", None)
    if pending_missing == "incident_id" and pending_question:
        reply_incidents = {m.group().upper() for m in INCIDENT.finditer(question)}
        if len(reply_incidents) == 1:
            context["incident_id"] = next(iter(reply_incidents))
        else:
            # Keep the pending incident question but allow service hints to refine follow-up.
            reply_services = {name for name in SERVICES if re.search(r"\b" + name + r"\b", question, re.I)}
            if len(reply_services) == 1:
                context["service_id"] = next(iter(reply_services))

    times = _times(active)
    followup_times = _times(question) if pending_question else []
    approval = "rollback" in active.lower() or "roll back" in active.lower()
    event = any(term in active.lower() for term in ("who owned", "who owns", "owner", "what failed", "what broke", "symptoms", "alerts"))
    if approval and event:
        if len(times) == 2:
            context["event_time"] = times[0]
            context["action_time"] = times[1]
        elif len(times) == 1:
            context["event_time"] = times[0]
    elif approval and len(times) == 1:
        context["action_time"] = times[0]
    elif event and len(times) == 1:
        context["event_time"] = times[0]
    if pending_missing in {"event_time", "action_time"} and len(followup_times) == 1:
        context[pending_missing] = followup_times[0]
    if "as known at" in active.lower() and len(times) == 2 and event and not approval:
        context["event_time"] = times[0]
        context["as_known_at_utc"] = times[1]
    elif "as known at" in active.lower() and len(times) == 1:
        # One instant may be the knowledge cutoff or the incident time; ask which.
        context.pop("event_time", None)
        context.pop("action_time", None)
    return context

def clarification_for_missing(missing: str | None, service_id: str | None) -> str:
    service = (service_id or "that service").strip().lower()
    if missing == "event_time":
        return (
            f"{service.capitalize()} ownership can change over time, so I need the UTC date and time you mean. "
            "You can either provide the incident date and time in UTC, or ask for the latest owner in the published registry instead."
        )
    if missing == "action_time":
        return (
            "Approval state can change over time, so I need the UTC action time you mean. "
            "Provide the date and time in UTC, or ask for the latest published approval record instead."
        )
    if missing == "service_id":
        return "Which service do you mean? Please name the service."
    if missing == "incident_id":
        return "Which incident ID should I check?"
    return "I need one more detail before I can answer."
