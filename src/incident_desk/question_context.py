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
    dates = {(int(m[1]), MONTHS[m[2].lower()], int(m[3])) for m in DATE.finditer(text)}
    if len(dates) == 1:
        day, month, year = next(iter(dates))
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
