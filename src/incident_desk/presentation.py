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


def service_phrase(service_id: Optional[str]) -> str:
    name = (service_id or "").strip().replace("_", " ")
    return f"the {name} service" if name else "the service"


def cap_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text
