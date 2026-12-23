from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Protocol

from .access import discoverable_but_unreadable, filter_records_for_read, normalize_persona
from .domain import Claim, EvidenceRecord, Outcome, fmt_utc, parse_utc
from .presentation import cap_first, readable_utc, service_phrase


class SourceAdapter(Protocol):
    source_kind: str

    def records(self) -> list[EvidenceRecord]: ...


@dataclass
class InMemorySourceAdapter:
    source_kind: str
    _records: list[EvidenceRecord]

    def records(self) -> list[EvidenceRecord]:
        return list(self._records)


def _as_known_filter(records: list[EvidenceRecord], as_known_at: Optional[datetime]) -> list[EvidenceRecord]:
    if as_known_at is None:
        return records
    return [r for r in records if r.recorded_at <= as_known_at]


def _has_valid_signature_and_approval(r: EvidenceRecord) -> bool:
    m = r.metadata
    # Synthetic demo flags only (not cryptographic verification). Missing/false is invalid.
    return m.get("signed") is True and m.get("signature_valid") is True and m.get("approval_status") == "approved"


def _interval_covers(r: EvidenceRecord, t: datetime) -> bool:
    if r.effective_from is None:
        return False
    if t < r.effective_from:
        return False
    if r.effective_to is None:
        return True
    return t < r.effective_to  # [start, end)


def resolve_ownership(
    *,
    persona: str,
    service_id: str,
    event_time: datetime,
    as_known_at: Optional[datetime],
    records: list[EvidenceRecord],
) -> Claim:
    relevant = [r for r in records if r.source_kind == "ownership_registry" and r.service_id == service_id]
    # Access pre-filter for no-discover: must not leak existence.
    if normalize_persona(persona) == "no_discover" and relevant:
        return Claim(
            claim_type="ownership_at_time",
            status=Outcome.INSUFFICIENT_EVIDENCE,
            text="I cannot verify this from authoritative sources available to this session.",
            citations=[],
            relevant_times={"event_time": fmt_utc(event_time)},
            basis={"access": "no_discover"},
        )

    # discover-only but unreadable
    disc_unread = discoverable_but_unreadable(persona, relevant)
    if disc_unread and not filter_records_for_read(persona, relevant):
        d = disc_unread[0]
        return Claim(
            claim_type="ownership_at_time",
            status=Outcome.ACCESS_REQUIRED,
            text="A relevant record exists, but I cannot use its contents to verify ownership. Contact the incident commander to request access or verification.",
            citations=[],
            relevant_times={"event_time": fmt_utc(event_time)},
            basis={"routing_metadata": d.routing_metadata, "access": "discover_only"},
        )

    readable = [r for r in filter_records_for_read(persona, relevant)]
    known = _as_known_filter(readable, as_known_at)
    # Only valid signed+approved registry records can establish ownership.
    candidates = [r for r in known if _has_valid_signature_and_approval(r) and _interval_covers(r, event_time)]
    # Deduplicate by exact record identity; then apply supersession.
    superseded = set()
    for r in candidates:
        if r.supersedes_version_id:
            superseded.add((r.source_id, r.supersedes_version_id))
        sv = r.metadata.get("corrects_version_id")
        if sv:
            superseded.add((r.source_id, sv))
    active = [r for r in candidates if (r.source_id, r.version_id) not in superseded]

    if not active:
        # Unknown/missing authoritative support is not denial.
        return Claim(
            claim_type="ownership_at_time",
            status=Outcome.INSUFFICIENT_EVIDENCE,
            text=f"No accessible authoritative ownership record covers {service_id} at {fmt_utc(event_time)}.",
            citations=[],
            relevant_times={"event_time": fmt_utc(event_time)},
            basis={"as_known_at": fmt_utc(as_known_at) if as_known_at else None},
        )

    # Conflict: multiple active records with different owners covering same instant.
    unique_owner_names = {r.metadata.get("owner") for r in active}
    if len(unique_owner_names) > 1:
        cites = [r.citation_for("owner_row") for r in sorted(active, key=lambda x: (x.source_id, x.version_id))]
        return Claim(
            claim_type="ownership_at_time",
            status=Outcome.NEEDS_REVIEW,
            text=f"Conflicting authoritative ownership records cover {service_id} at {fmt_utc(event_time)}; human review required.",
            citations=cites,
            relevant_times={"event_time": fmt_utc(event_time)},
            basis={"as_known_at": fmt_utc(as_known_at) if as_known_at else None, "conflict": True},
            display_text=(
                f"{cap_first(service_phrase(service_id))} has conflicting authoritative ownership records "
                f"at {readable_utc(event_time)}; human review is required."
            ),
        )

    # Pick the deterministically latest recorded active record (same owner case) for auditability.
    chosen = sorted(active, key=lambda r: (r.recorded_at, r.version_id))[-1]
    owner = chosen.metadata.get("owner")
    all_known = _as_known_filter(readable, None)
    later_record_supersedes_chosen = any(
        (r.supersedes_version_id == chosen.version_id or r.metadata.get("corrects_version_id") == chosen.version_id)
        and r.service_id == service_id
        and _has_valid_signature_and_approval(r)
        for r in all_known
    )
    chosen_is_correction = bool(chosen.supersedes_version_id or chosen.metadata.get("corrects_version_id"))
    correction_related = later_record_supersedes_chosen or chosen_is_correction
    basis = {
        "as_known_at": fmt_utc(as_known_at) if as_known_at else None,
        "snapshot_mode": "as_known_at_T" if as_known_at else "latest_available",
        "later_correction_exists": correction_related,
        "recorded_at": fmt_utc(chosen.recorded_at),
        "effective_from": fmt_utc(chosen.effective_from) if chosen.effective_from else None,
        "effective_to": fmt_utc(chosen.effective_to) if chosen.effective_to else None,
        "supersedes_version_id": chosen.supersedes_version_id or chosen.metadata.get("corrects_version_id"),
    }
    text = f"{service_id} owner at {fmt_utc(event_time)} was {owner}."
    if later_record_supersedes_chosen and as_known_at is not None:
        text += " (Historical view: based on records known at the selected cutoff; a later correction exists.)"
    if chosen_is_correction and as_known_at is None:
        text += " (Latest available authoritative snapshot; this record corrects earlier history.)"
    display_text = f"{cap_first(service_phrase(service_id))} was owned by {owner} at {readable_utc(event_time)}."
    if later_record_supersedes_chosen and as_known_at is not None:
        display_text += " This is a historical view; a later correction exists."
    if chosen_is_correction and as_known_at is None:
        display_text += " This is the latest authoritative snapshot and includes a correction."
    return Claim(
        claim_type="ownership_at_time",
        status=Outcome.ANSWERED,
        text=text,
        citations=[chosen.citation_for("owner_row")],
        relevant_times={"event_time": fmt_utc(event_time)},
        basis=basis,
        display_text=display_text,
    )


def resolve_alerts(*, persona: str, service_id: str, event_time: datetime, records: list[EvidenceRecord]) -> Claim:
    relevant = [r for r in records if r.source_kind == "alert" and r.service_id == service_id]
    if normalize_persona(persona) == "no_discover" and relevant:
        return Claim("alerts_observed", Outcome.INSUFFICIENT_EVIDENCE,
                     "I cannot verify this from authoritative sources available to this session.", [], {"event_time": fmt_utc(event_time)}, {"access": "no_discover"})
    disc_unread = discoverable_but_unreadable(persona, relevant)
    if disc_unread and not filter_records_for_read(persona, relevant):
        d = disc_unread[0]
        return Claim("alerts_observed", Outcome.ACCESS_REQUIRED,
                     "A relevant alert record exists, but I cannot use its contents. Contact the incident commander to request access or verification.",
                     [], {"event_time": fmt_utc(event_time)}, {"routing_metadata": d.routing_metadata, "access": "discover_only"})
    readable = filter_records_for_read(persona, relevant)
    # bounded: alerts with observed_at within +/- 10 minutes of event_time
    window = []
    for r in readable:
        obs = parse_utc(r.metadata["observed_at"])
        if abs((obs - event_time).total_seconds()) <= 10 * 60:
            window.append((obs, r))
    window.sort(key=lambda x: x[0])
    if not window:
        return Claim("alerts_observed", Outcome.INSUFFICIENT_EVIDENCE,
                     f"No accessible alert evidence found for {service_id} near {fmt_utc(event_time)}. Absence of alert evidence is not proof of health.",
                     [], {"event_time": fmt_utc(event_time)}, {"coverage_checked": "checkout alert fixtures only"})
    cites = [r.citation_for("alert") for _, r in window]
    texts = [r.spans["alert"].text for _, r in window]
    details = []
    for obs, r in window:
        raw = r.spans["alert"].text
        symptom = raw.split("alert:", 1)[1].strip().rstrip(".") if "alert:" in raw else raw.rstrip(".")
        details.append(f"at {readable_utc(obs)}, {symptom}")
    display_text = (
        f"{cap_first(service_phrase(service_id))} showed observed alert evidence near "
        f"{readable_utc(event_time)}: " + "; ".join(details) + "."
    )
    return Claim("alerts_observed", Outcome.ANSWERED,
                 f"Observed alert evidence for {service_id}: " + " | ".join(texts),
                 cites, {"event_time": fmt_utc(event_time)}, {"count": len(window)},
                 display_text=display_text)


def resolve_runbook(*, persona: str, service_id: str, question: str, records: list[EvidenceRecord]) -> Claim:
    relevant = [r for r in records if r.source_kind == "runbook" and r.service_id == service_id]
    if normalize_persona(persona) == "no_discover" and relevant:
        return Claim("runbook_guidance", Outcome.INSUFFICIENT_EVIDENCE,
                     "I cannot verify this from authoritative sources available to this session.", [], {}, {"access": "no_discover"})
    disc_unread = discoverable_but_unreadable(persona, relevant)
    if disc_unread and not filter_records_for_read(persona, relevant):
        d = disc_unread[0]
        return Claim("runbook_guidance", Outcome.ACCESS_REQUIRED,
                     "A relevant runbook record exists, but I cannot use its contents. Contact the incident commander to request access or verification.",
                     [], {}, {"routing_metadata": d.routing_metadata, "access": "discover_only"})
    readable = filter_records_for_read(persona, relevant)
    q = question.lower()
    is_timeout = "timeout" in q or "runbook" in q
    if not is_timeout:
        return Claim("runbook_guidance", Outcome.UNSUPPORTED_REQUEST,
                     "Only the narrow checkout-timeout runbook lookup is implemented in this Phase 1 slice.",
                     [], {}, {"supported": "checkout timeout runbook lookup"})
    # Only signed+approved runbooks are authoritative procedure sources; untrusted/tampered content is ignored.
    candidates = [
        r for r in readable
        if (("timeout" in str(r.metadata.get("title", "")).lower() or "timeout" in str(r.metadata.get("applies_to", "")).lower())
            and bool(r.metadata.get("signed")) and bool(r.metadata.get("approved")) and not bool(r.metadata.get("tampered")))
    ]
    if not candidates:
        return Claim("runbook_guidance", Outcome.INSUFFICIENT_EVIDENCE,
                     f"No accessible authoritative runbook evidence found for {service_id} timeout.", [], {}, {})
    chosen = sorted(candidates, key=lambda r: (r.recorded_at, r.version_id))[-1]
    title = chosen.metadata.get("title") or "Runbook"
    display_text = (
        f"{title} for {service_phrase(service_id)} (recorded {readable_utc(chosen.recorded_at)}) recommends: "
        f"{chosen.spans['diagnostics'].text} It does not grant approval for state-changing actions."
    )
    return Claim(
        "runbook_guidance",
        Outcome.ANSWERED,
        "Runbook recommends diagnostics first: " + chosen.spans["diagnostics"].text + " Runbook guidance does not grant approval for state-changing actions.",
        [chosen.citation_for("diagnostics"), chosen.citation_for("rollback_guard")],
        {},
        {
            "runbook_title": chosen.metadata.get("title"),
            "recorded_at": fmt_utc(chosen.recorded_at),
            "note": "procedure_only_not_approval",
            "ignored_untrusted_content": True,
        },
        display_text=display_text,
    )


def resolve_approval(
    *,
    persona: str,
    incident_id: Optional[str],
    service_id: str,
    action: str,
    action_time: datetime,
    records: list[EvidenceRecord],
) -> Claim:
    relevant = [r for r in records if r.source_kind in {"approval_grant", "approval_revocation"} and r.service_id == service_id]
    if normalize_persona(persona) == "no_discover" and relevant:
        return Claim("approval_status", Outcome.INSUFFICIENT_EVIDENCE,
                     "I cannot verify this from authoritative sources available to this session.", [], {"action_time": fmt_utc(action_time)}, {"access": "no_discover"})
    disc_unread = discoverable_but_unreadable(persona, relevant)
    if disc_unread and not filter_records_for_read(persona, relevant):
        d = disc_unread[0]
        return Claim("approval_status", Outcome.ACCESS_REQUIRED,
                     "A relevant approval record exists, but I cannot use its contents. Contact the incident commander to request access or verification.",
                     [], {"action_time": fmt_utc(action_time)}, {"routing_metadata": d.routing_metadata, "access": "discover_only"})

    readable = filter_records_for_read(persona, relevant)
    grants = [r for r in readable if r.source_kind == "approval_grant" and r.metadata.get("incident_id") == incident_id and r.metadata.get("action") == action]
    revocations = [r for r in readable if r.source_kind == "approval_revocation" and r.metadata.get("incident_id") == incident_id and r.metadata.get("action") == action]

    # find revocation applicable at action time (recorded/effective at or before? use effective_at)
    applicable_rev = None
    for r in revocations:
        eff = parse_utc(r.metadata["effective_at"])
        if eff <= action_time and r.metadata.get("signed") and r.metadata.get("approval_status") == "revoked":
            applicable_rev = r

    applicable_grant = None
    for r in grants:
        ef = parse_utc(r.metadata["effective_from"])
        et = parse_utc(r.metadata["effective_to"]) if r.metadata.get("effective_to") else None
        in_window = ef <= action_time and (et is None or action_time < et)
        if in_window and r.metadata.get("signed") and r.metadata.get("approval_status") == "approved":
            applicable_grant = r

    if applicable_rev is not None:
        # Signed revocation is accessible proof of "not authorized" for this incident/action/time.
        text = (
            f"Rollback is not authorized under the recorded approval for {incident_id} at {fmt_utc(action_time)}. "
            "Contact and verify with the incident commander."
        )
        cites = [applicable_rev.citation_for("revocation")]
        basis = {"incident_id": incident_id, "action": action, "revocation_recorded_at": fmt_utc(applicable_rev.recorded_at)}
        if applicable_grant is not None:
            cites.append(applicable_grant.citation_for("grant"))
            basis["grant_also_present_but_revoked_or_expired_context"] = True
        display_text = (
            f"{cap_first(action)} for {service_phrase(service_id)} on {incident_id} is not authorized at "
            f"{readable_utc(action_time)} under the recorded approval. Contact the incident commander to verify."
        )
        return Claim(
            "approval_status", Outcome.ANSWERED, text, cites,
            {"action_time": fmt_utc(action_time), "incident_id": incident_id or ""}, basis,
            display_text=display_text,
        )

    if applicable_grant is None:
        # No accessible applicable grant. This is NOT an inferred denial.
        return Claim(
            "approval_status",
            Outcome.INSUFFICIENT_EVIDENCE,
            f"I cannot establish authorization for {action} on {incident_id or 'the incident'} at {fmt_utc(action_time)} from accessible records. "
            "Absence of accessible approval is not proof of denial; contact and verify with the incident commander.",
            [],
            {"action_time": fmt_utc(action_time), "incident_id": incident_id or ""},
            {"incident_id": incident_id, "action": action},
        )

    # Grant exists and no applicable revocation found.
    return Claim(
        "approval_status",
        Outcome.ANSWERED,
        f"{action} is authorized for {incident_id} at {fmt_utc(action_time)} under the recorded approval (subject to recorded validity window).",
        [applicable_grant.citation_for("grant")],
        {"action_time": fmt_utc(action_time), "incident_id": incident_id or ""},
        {"incident_id": incident_id, "action": action, "grant_recorded_at": fmt_utc(applicable_grant.recorded_at)},
        display_text=(
            f"{cap_first(action)} for {service_phrase(service_id)} on {incident_id} is authorized at "
            f"{readable_utc(action_time)} under the recorded approval."
        ),
    )
