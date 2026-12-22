from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
import uuid
from typing import Any

MAX_EVENTS = 200
MAX_RECENT = 50


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex[:12]


@dataclass
class RoleBucket:
    requests_total: int = 0
    outcomes: Counter[str] = field(default_factory=Counter)
    errors: Counter[str] = field(default_factory=Counter)
    durations_ms: deque[int] = field(default_factory=lambda: deque(maxlen=MAX_EVENTS))
    recent: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=MAX_RECENT))


class TelemetryStore:
    """Bounded, in-memory, per-persona telemetry. No global cross-persona aggregates."""

    def __init__(self) -> None:
        self._lock = Lock()
        self.started_at = _now()
        self._by_role: dict[str, RoleBucket] = {}

    def record(self, entry: dict[str, Any]) -> None:
        from .access import normalize_persona

        role = normalize_persona(entry.get("persona"))
        with self._lock:
            bucket = self._by_role.setdefault(role, RoleBucket())
            bucket.requests_total += 1
            bucket.outcomes[entry.get("outcome", "UNKNOWN")] += 1
            if entry.get("http_status", 200) >= 500 or entry.get("outcome") == "UNAVAILABLE":
                bucket.errors[entry.get("error_category", "server_error")] += 1
            bucket.durations_ms.append(int(entry.get("duration_ms", 0)))
            bucket.recent.appendleft(entry)

    def snapshot(self, *, persona: str) -> dict[str, Any]:
        from .access import normalize_persona

        role = normalize_persona(persona)
        with self._lock:
            bucket = self._by_role.get(role, RoleBucket())
            durations = sorted(bucket.durations_ms)
            def pct(p: float) -> int:
                if not durations:
                    return 0
                k = min(len(durations) - 1, int(round((p / 100) * (len(durations) - 1))))
                return durations[k]
            recent = [self._filter_entry(e, role) for e in list(bucket.recent)[:20]]
            return {
                "since_process_start": True,
                "started_at": self.started_at,
                "persona_scope": role,
                "requests_total": bucket.requests_total,
                "outcome_counts": dict(bucket.outcomes),
                "error_counts": dict(bucket.errors),
                "duration_ms": {
                    "count": len(durations),
                    "min": min(durations) if durations else 0,
                    "p50": pct(50),
                    "p95": pct(95),
                    "max": max(durations) if durations else 0,
                },
                "recent_events": recent,
                "notes": "In-memory bounded per-persona aggregates; not persistent and not cross-worker.",
            }

    def _filter_entry(self, e: dict[str, Any], role: str) -> dict[str, Any]:
        # Raw question never stored. Restricted roles see no question kinds, source details,
        # or other personas' events (buckets are already persona-scoped).
        base = {
            "request_id": e.get("request_id"),
            "outcome": e.get("outcome"),
            "http_status": e.get("http_status"),
            "duration_ms": e.get("duration_ms"),
            "stages": [
                {"stage": s.get("stage"), "status": s.get("status"), "duration_ms": s.get("duration_ms")}
                for s in e.get("stages", [])
            ],
            "access": role,
        }
        if role == "on_call":
            base["question_kind"] = e.get("question_kind")
            base["stages"] = e.get("stages", [])
            return base
        # discover_only / no_discover: no question kinds, no source/span details.
        return base

    def reset_for_tests(self) -> None:
        with self._lock:
            self.started_at = _now()
            self._by_role.clear()


telemetry = TelemetryStore()
