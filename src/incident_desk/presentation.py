from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def readable_utc(dt: datetime) -> str:
    dt = dt.astimezone(timezone.utc)
    return f"{dt.day} {_MONTHS[dt.month - 1]} {dt.year}, {dt:%H:%M} UTC"


def readable_utc_12h(dt: datetime) -> str:
    """Use an explicit AM/PM clock for the on-call answer; keep UTC unambiguous."""
    dt = dt.astimezone(timezone.utc)
    hour = dt.hour % 12 or 12
    period = "a.m." if dt.hour < 12 else "p.m."
    return f"{hour}:{dt.minute:02d} {period} UTC on {dt.day} {_MONTHS[dt.month - 1]} {dt.year}"


def service_phrase(service_id: Optional[str]) -> str:
    name = (service_id or "").strip().replace("_", " ")
    return f"the {name} service" if name else "the service"


def cap_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text
