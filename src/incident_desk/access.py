from __future__ import annotations


from .domain import AccessDecision, EvidenceRecord


# Phase 1 demo personas are simulations over fictional data (not auth).
# Unknown/typo personas fail closed to no_discover (never on-call).
PERSONAS = {
    "public": "no_discover",
    "no_discover": "no_discover",
    "discover_only_engineer": "discover_only",
    "discover_only": "discover_only",
    "on_call_engineer": "on_call",
    "on_call": "on_call",
}


def normalize_persona(persona: str | None) -> str:
    key = (persona or "").strip().lower()
    return PERSONAS.get(key, "no_discover")


def access_decision(persona: str | None, record: EvidenceRecord) -> AccessDecision:
    role = normalize_persona(persona)
    kind = record.source_kind

    # Explicit per-record rules (small, testable). Default deny.
    if role == "no_discover":
        # No-discover: do not reveal existence/metadata.
        return AccessDecision(False, False, {}, denial_reason="no_discover")

    if role == "discover_only":
        # Can discover selected internal records exist, but cannot read content.
        if kind in {"ownership_registry", "runbook", "alert"}:
            return AccessDecision(
                True,
                False,
                routing_metadata={
                    "record_kind": kind,
                    "service_id": record.service_id,
                    "access_request_route": "Contact incident commander to request access or verification.",
                },
                denial_reason="discover_only_no_read",
            )
        return AccessDecision(False, False, {}, denial_reason="not_discoverable")

    # on_call (demo) can read permitted fictional records.
    if role == "on_call":
        if kind in {"ownership_registry", "runbook", "alert", "approval_grant", "approval_revocation"}:
            return AccessDecision(True, True, {"record_kind": kind, "service_id": record.service_id})
        return AccessDecision(False, False, {}, denial_reason="unknown_kind")

    return AccessDecision(False, False, {}, denial_reason="default_deny")


def filter_records_for_read(persona: str | None, records: list[EvidenceRecord]) -> list[EvidenceRecord]:
    return [r for r in records if access_decision(persona, r).can_read]


def discoverable_but_unreadable(persona: str | None, records: list[EvidenceRecord]) -> list[AccessDecision]:
    out = []
    for r in records:
        d = access_decision(persona, r)
        if d.can_discover and not d.can_read:
            out.append(d)
    return out


def no_discover_leak(persona: str | None, records: list[EvidenceRecord]) -> bool:
    """True when policy requires no existence signal for relevant records."""
    role = normalize_persona(persona)
    if role != "no_discover":
        return False
    # if any relevant record exists, no_discover must not see metadata/counts.
    return len(records) > 0
