from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional


def parse_utc(value: str) -> datetime:
    """Parse ISO-8601 timestamp requiring explicit timezone; normalize to UTC."""
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        raise ValueError("timezone required")
    return dt.astimezone(timezone.utc)


def fmt_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class Outcome(str, Enum):
    ANSWERED = "ANSWERED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    ACCESS_REQUIRED = "ACCESS_REQUIRED"
    UNAVAILABLE = "UNAVAILABLE"
    UNSUPPORTED_REQUEST = "UNSUPPORTED_REQUEST"
    CLARIFICATION_NEEDED = "CLARIFICATION_NEEDED"


class TimeView(str, Enum):
    AS_KNOWN_AT_T = "as_known_at_T"
    LATEST_AVAILABLE = "latest_available"


@dataclass(frozen=True)
class Citation:
    source_id: str
    version_id: str
    span_id: str

    def label(self) -> str:
        return f"{self.source_id}@{self.version_id}#{self.span_id}"


@dataclass(frozen=True)
class Span:
    span_id: str
    text: str
    locator: str = ""  # row/field/passage identifier


@dataclass(frozen=True)
class EvidenceRecord:
    source_id: str
    version_id: str
    source_kind: str
    service_id: Optional[str]
    recorded_at: datetime
    effective_from: Optional[datetime] = None
    effective_to: Optional[datetime] = None
    supersedes_version_id: Optional[str] = None
    spans: dict[str, Span] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def citation_for(self, span_id: str) -> Citation:
        if span_id not in self.spans:
            raise KeyError(f"unknown span {span_id} for {self.source_id}@{self.version_id}")
        return Citation(self.source_id, self.version_id, span_id)


@dataclass(frozen=True)
class Claim:
    claim_type: str
    status: Outcome
    text: str
    citations: list[Citation] = field(default_factory=list)
    relevant_times: dict[str, str] = field(default_factory=dict)
    basis: dict[str, Any] = field(default_factory=dict)
    display_text: str = ""


@dataclass(frozen=True)
class AccessDecision:
    can_discover: bool
    can_read: bool
    # routing metadata allowed when discoverable but unreadable
    routing_metadata: dict[str, Any] = field(default_factory=dict)
    denial_reason: str = ""  # audit-only; never expose to no-discover/public surfaces


@dataclass
class AskRequest:
    question: str
    incident_id: Optional[str] = None
    service_id: Optional[str] = None
    event_time: Optional[str] = None
    action_time: Optional[str] = None
    time_view: Optional[str] = None
    demo_persona: str = "on_call_engineer"
    action: Optional[str] = None
    as_known_at_utc: Optional[str] = None

    def normalized_time_view(self) -> TimeView:
        if self.time_view == TimeView.AS_KNOWN_AT_T.value:
            return TimeView.AS_KNOWN_AT_T
        return TimeView.LATEST_AVAILABLE


@dataclass
class AskResponse:
    outcome: Outcome
    complete: bool
    claims: list[Claim]
    unresolved: list[dict[str, Any]]
    basis: dict[str, Any]
    safe_next_step: str
    resolved_records: list[EvidenceRecord] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome.value,
            "complete": self.complete,
            "claims": [
                {
                    "claim_type": c.claim_type,
                    "status": c.status.value,
                    "text": c.text,
                    "display_text": c.display_text or c.text,
                    "citations": [cit.__dict__ for cit in c.citations],
                    "relevant_times": c.relevant_times,
                    "basis": c.basis,
                }
                for c in self.claims
            ],
            "unresolved": self.unresolved,
            "basis": self.basis,
            "safe_next_step": self.safe_next_step,
        }
