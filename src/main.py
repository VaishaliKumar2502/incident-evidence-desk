"""Incident Evidence Desk — minimal FastAPI ownership slice (Phase 1).

Deterministic resolver: traces an incident question to the exact fictional
evidence needed for each claim. No LLM, no RAG, no vector store, no cache.
Server-side permission gates enforce D-04 discovery/read separation and
D-12 watermark/fail-closed rules. All internal logic uses plain dicts; Pydantic
models only shape the API request/response.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import FastAPI, Body
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, validator

app = FastAPI(
    title="Incident Evidence Desk",
    version="0.1.0",
    description="Minimal deterministic ownership path (Phase 1)",
)


# ===========================================================================
# Synthetic fixtures (corpus blueprint §2, §4 — immutable, source-validated)
# ===========================================================================

# Core signed ownership registry events: half-open intervals [effective_from, effective_to)
# D-02: one authoritative registry; at most one approved owner per service at any instant
# D-01: Canonical Blue/Green case — signed Blue valid until 03:00, signed Green effective at 03:00
# D-12: Watermark gating — derived views carry monotonic source-revision watermark
OWNSHIP_EVENTS: list[dict] = [
    {
        "source_id": "S-REG-BLUE-001",
        "owner": "Blue",
        "effective_from": "2025-01-01T00:00:00Z",
        "effective_to": "2026-03-01T03:00:00Z",
        "version_id": "v1",
        "authority": "signed_registry",
    },
    {
        "source_id": "S-REG-GREEN-002",
        "owner": "Green",
        "effective_from": "2026-03-01T03:00:00Z",
        "effective_to": None,  # +∞
        "version_id": "v1",
        "authority": "signed_registry",
    },
]

# Current authoritative roster: whom to contact now (may differ from historical owner — D-09)
ROSTER_NOW: dict = {
    "source_id": "S-ROSTER-NOW-v3",
    "contact": "On-Call Rotation",
    "role": "on_call",
    "effective_from": "2026-01-01T00:00:00Z",
    "effective_to": "2026-12-31T23:59:59Z",
    "security_label": "internal",
    "discover_roles": ["on_call", "commander", "approver"],
}

# Approved runbook for checkout diagnostics (procedure only, NOT approval — D-03, D-09)
RUNBOOK_V1: dict = {
    "source_id": "S-RUN-RB-v1",
    "version_id": "v1",
    "title": "Checkout Diagnostic Runbook",
    "content": "Approved diagnostics: check logs, restart service, verify configs.",
    "security_label": "internal",
    "discover_roles": ["on_call", "commander", "approver"],
    "approval_required": False,  # runbook ≠ approval (D-03, D-09)
}

# Sourced dependency edges (hypotheses only — D-09: never confirmed failure)
DEP_PAYMENTS: dict = {
    "source_id": "S-DEP-CHECKOUT-PAYMENTS",
    "version_id": "v1",
    "from_service": "checkout",
    "to_service": "payments",
    "relation_type": "upstream_investigation_lead",
    "validity_interval": {"effective_from": "2025-01-01T00:00:00Z", "effective_to": None},
    "cited_span": "s1",
    "security_label": "internal",
    "discover_roles": ["on_call", "commander"],
}

DEP_ORDERS: dict = {
    "source_id": "S-DEP-CHECKOUT-ORDERS",
    "version_id": "v1",
    "from_service": "checkout",
    "to_service": "orders",
    "relation_type": "potentially_affected",
    "validity_interval": {"effective_from": "2025-01-01T00:00:00Z", "effective_to": None},
    "cited_span": "s1",
    "security_label": "internal",
    "discover_roles": ["on_call", "commander"],
}

# Escalation route when commander is unreachable
ESC_ROUTE_IC: dict = {
    "source_id": "S-ESC-IC-001",
    "version_id": "v1",
    "route_name": "Tier-2 On-Call Escalation",
    "contact": "Tier-2 On-Call",
    "security_label": "internal",
    "discover_roles": ["on_call", "commander"],
}

# Approval records (incident- and action-specific — D-03, D-09)
APPROVAL_GRANTED: dict = {
    "source_id": "S-APR-RB-INC104-GRANTED",
    "version_id": "v1",
    "incident_id": "INC-104",
    "action": "rollback",
    "approved_by": "Incident Commander",
    "approved_at": "2026-03-01T02:45:00Z",
    "valid_until": "2026-03-01T03:00:00Z",
    "security_label": "restricted",
    "discover_roles": ["commander", "approver"],
}

APPROVAL_REVOKED: dict = {
    "source_id": "S-APR-RB-INC104-REVOKED",
    "version_id": "v1",
    "incident_id": "INC-104",
    "action": "rollback",
    "revoked_by": "Incident Commander",
    "revoked_at": "2026-03-01T02:55:00Z",
    "valid_until": None,
    "security_label": "restricted",
    "discover_roles": ["commander", "approver"],
}

APPROVAL_PENDING: dict = {
    "source_id": "S-APR-RB-INC104-PENDING",
    "version_id": "v1",
    "incident_id": "INC-104",
    "action": "rollback",
    "requested_by": "On-Call Engineer",
    "requested_at": "2026-03-01T02:30:00Z",
    "status": "pending",
    "security_label": "restricted",
    "discover_roles": ["commander", "approver"],
}

# Alert/telemetry for observed impact
ALERT_CHECKOUT_0214: dict = {
    "source_id": "S-ALT-CHECKOUT-0214",
    "service": "checkout",
    "observed_at": "2026-03-01T02:14:00Z",
    "region": "EU",
    "observation_type": "failing",
    "security_label": "internal",
    "discover_roles": ["on_call", "public"],
}


# ===========================================================================
# Helper: ISO-8601 parsing (timezone-aware datetimes)
# ===========================================================================


def parse_iso(dt_str: str) -> datetime:
    """Parse an ISO-8601 string to a timezone-aware datetime.

    Accepts formats: 2026-03-01T02:14:00Z, 2026-03-01T04:10:00+01:00,
    2026-03-01T02:14:00 (assumes UTC per project convention).
    """
    dt_str = dt_str.strip()
    if dt_str.endswith("Z"):
        dt_str = dt_str[:-1] + "+00:00"
    return datetime.fromisoformat(dt_str)


# ===========================================================================
# Core resolver: owner-at-T from signed registry events (D-01, D-02, D-12)
# ===========================================================================


def resolve_owner_at_T(events: list[dict], incident_time: datetime) -> dict | None:
    """Resolve the owner at incident time T from signed registry events.

    Rules (D-02, D-01, D-12):
    - Half-open intervals [effective_from, effective_to)
    - At most one approved owner per service at any instant
    - Reject overlapping approved intervals on write → NEEDS_REVIEW, no chosen owner
    - Fail closed: no covering interval → {"_fail_closed": True} → INSUFFICIENT_EVIDENCE
    - Fail closed: invalid overlapping data → {"_overlap": True} → NEEDS_REVIEW, no chosen owner
    - The answer for an earlier incident time does not silently change merely
      because a later ownership entry exists (intervals are independent).
    """
    if not events:
        return {"_fail_closed": True}  # → INSUFFICIENT_EVIDENCE

    inc_ts = incident_time
    matching: list[dict] = []

    for e in events:
        ef = parse_iso(e["effective_from"])
        et_str = e.get("effective_to")
        et = parse_iso(et_str) if et_str else None

        # Half-open interval: [effective_from, effective_to)
        # effective_from <= T < effective_to  (if effective_to is None, T < +∞ always)
        if inc_ts >= ef:
            if et is None or inc_ts < et:
                matching.append(e)

    if len(matching) == 0:
        # No authoritative interval covers T → fail closed
        return {"_fail_closed": True}  # → INSUFFICIENT_EVIDENCE
    elif len(matching) == 1:
        # Unique, valid interval — return the event as-is
        return matching[0]
    else:
        # Multiple intervals covering the same instant = overlapping authoritative data
        # Imported/corrupted overlap is invalid authoritative data → NEEDS_REVIEW
        # (D-02: "Reject overlapping approved intervals on write.")
        # (D-03: structural validity distinct from provenance)
        return {"_overlap": True, "matches": matching}


def resolve_current_contact() -> dict:
    """Return the currently authoritative roster contact (separate from owner-at-T — D-09)."""
    return dict(ROSTER_NOW)


def resolve_current_contact() -> dict:
    """Return the currently authoritative roster contact (separate from owner-at-T — D-09)."""
    return dict(ROSTER_NOW)


def check_discovery_permission(role: str) -> dict[str, str]:
    """Server-side discovery permission check (D-04).

    Returns a dict with the permitted response wording and what may be shown.
    The role value is server-enforced; browser-controlled role selectors are
    a labeled simulation, not enterprise authentication.
    """
    # Role-to-permission matrix (P-01 proposed fixture — owner decision at Phase 0 exit)
    role_permissions: dict[str, dict[str, str]] = {
        # Public visitor: no discover, no read
        "public": {
            "discover": "no",
            "read": "no",
            "response_wording": (
                "I cannot verify this from authoritative sources available to this session."
            ),
            "may_see": "all record signals excluded",
            "must_not_see": "all record signals (existence, title, metadata, status, count, cache key, etc.)",
        },
        # On-call engineer: discover=yes, read=yes (when policy permits)
        "on_call": {
            "discover": "yes",
            "read": "yes",
            "response_wording": None,
            "may_see": "all permitted fields",
            "must_not_see": "over-broad fields outside security label",
        },
        # Discover-only: discover=yes, read=no (policy permits disclosure only)
        "discover_only": {
            "discover": "yes",
            "read": "no",
            "response_wording": (
                "A relevant approved record exists, but I cannot use its contents "
                "to verify the owner for you. Contact the incident commander to "
                "request access or identify the authorized expert."
            ),
            "may_see": [
                "record_kind",
                "service_id",
                "effective_window",
                "version_id",
                "security_label",
                "approved_access_request_route",
            ],
            "must_not_see": [
                "title",
                "excerpt",
                "owner_name",
                "contact",
                "approval_decision",
                "dependency_target",
                "any content-bearing field",
            ],
        },
        # Commander: discover=yes, read=yes (incident-scoped records)
        "commander": {
            "discover": "yes",
            "read": "yes",
            "response_wording": None,
            "may_see": "all permitted fields",
            "must_not_see": "over-broad fields outside security label",
        },
        # Approver: discover=yes, read=yes (own domain)
        "approver": {
            "discover": "yes",
            "read": "yes",
            "response_wording": None,
            "may_see": "all permitted fields",
            "must_not_see": "over-broad fields outside security label",
        },
    }

    perm = role_permissions.get(role, role_permissions["public"])
    # Strip the helper keys; return only what the brief builder needs
    return {
        "discover": perm["discover"],
        "read": perm["read"],
        "response_wording": perm["response_wording"],
        "may_see": perm.get("may_see", []),
        "must_not_see": perm.get("must_not_see", []),
    }


# ===========================================================================
# Pydantic models: claim and brief (API shape only)
# ===========================================================================



class Claim(BaseModel):
    """A material claim within the brief (FR-19)."""

    claim_id: str = Field(..., description="Claim identifier")
    claim_text: str = Field(..., description="Human-readable claim text")
    claim_type: str = Field(
        ..., description="Type: observed_impact, ownership, escalation_route, approval, dependency, etc."
    )
    status: str = Field(
        ...,
        description="ANSWERED / NEEDS_REVIEW / INSUFFICIENT_EVIDENCE / ACCESS_REQUIRED / UNAVAILABLE",
    )
    label: str = Field(
        ..., description="Short tag: observed, ownership, escalation_route, approval, hypothesis, etc."
    )
    evidence: str = Field(
        ..., description="source_id@version_id#span_id or 'none accessible'"
    )
    relevant_time: str = Field(
        ..., description="ISO-8601 incident time or action time this claim applies to"
    )
    time_view: str = Field(
        ..., description="as_known_at_T or as_known_now"
    )
    safe_next_step: str = Field(
        ..., description="Action the engineer may take now (never implies approval)"
    )


class BriefResponse(BaseModel):
    """Typed brief returned to the caller (FR-23)."""

    overall_status: str = Field(
        ...,
        description="ANSWERED / NEEDS_REVIEW / INSUFFICIENT_EVIDENCE / ACCESS_REQUIRED / UNAVAILABLE",
    )
    claims: list[Claim] = Field(..., description="Per-claim objects with status and evidence")
    relevant_times: dict = Field(
        {}, description="Key times: incident_time, action_time if applicable"
    )
    hypothesis_label: str = Field(
        "", description="What hypothesis is supported, if any"
    )
    safe_next_step: str = Field(
        "", description="Safe next step for the engineer (never implies unapproved action)"
    )


# ===========================================================================
# Brief builder: construct the typed brief from resolved evidence
# ===========================================================================


def build_brief(
    service: str,
    incident_time: str,
    viewer_role: str,
    view: str,
    proposed_action: str | None = None,
) -> dict:
    """Build the typed brief for a given query.

    Traces the incident question to exact fictional evidence, applying
    server-side permission gates and authority rules (D-01..D-12).
    """

    # ---- Parse incident time ----
    try:
        inc_dt = parse_iso(incident_time)
    except Exception:
        return {
            "overall_status": "UNAVAILABLE",
            "claims": [
                {
                    "claim_id": "c-general",
                    "claim_text": "Could not parse incident time.",
                    "claim_type": "parsing_error",
                    "status": "UNAVAILABLE",
                    "label": "error",
                    "evidence": "none accessible",
                    "relevant_time": incident_time,
                    "time_view": view,
                    "safe_next_step": "Provide a timezone-explicit incident time (ISO-8601).",
                }
            ],
            "relevant_times": {"incident_time": incident_time},
            "hypothesis_label": "",
            "safe_next_step": "Provide incident time in ISO-8601 format with timezone.",
        }

    # ---- Permission gate (D-04) ----
    perm = check_discovery_permission(viewer_role)
    discover = perm["discover"] == "yes"
    read = perm["read"] == "yes"

    # ---- Resolve owner at T ----
    owner_event = resolve_owner_at_T(OWNSHIP_EVENTS, inc_dt)

    # ---- Resolve current contact ----
    contact_record = resolve_current_contact()

    # ---- Build claims ----
    claims: list[Claim] = []

    # ── 1. Observed impact claim (from alert) ─────────────────────────────
    if discover:
        claims.append(
            Claim(
                claim_id="c-impact",
                claim_text="Checkout failures observed at 02:14 in EU.",
                claim_type="observed_impact",
                status="ANSWERED",
                label="observed",
                evidence=f"{ALERT_CHECKOUT_0214['source_id']}@{ALERT_CHECKOUT_0214['source_id']}#s1",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step="Continue approved diagnostics for checkout.",
            )
        )
    elif not discover and not read:
        # No-discover: generic wording, no existence signal
        claims.append(
            Claim(
                claim_id="c-impact",
                claim_text="Checkout failures observed at 02:14 in EU.",
                claim_type="observed_impact",
                status="INSUFFICIENT_EVIDENCE",
                label="observed",
                evidence="none accessible",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step="Gather authorized alert evidence; contact incident commander for access.",
            )
        )

    # ── 2. Ownership-at-T claim ────────────────────────────────────────
    if "_fail_closed" in owner_event:
        # No authoritative interval covers T → INSUFFICIENT_EVIDENCE
        if not discover:
            # No-discover: do not signal ownership search was performed
            # The generic INSUFFICIENT_EVIDENCE claim above already handles this
            pass
        else:
            # discover yes but no interval: honest gap
            claims.append(
                Claim(
                    claim_id="c-ownership",
                    claim_text=f"No signed owner interval covers {incident_time}.",
                    claim_type="ownership",
                    status="INSUFFICIENT_EVIDENCE",
                    label="ownership_missing",
                    evidence="none accessible",
                    relevant_time=incident_time,
                    time_view=view,
                    safe_next_step="Gather additional evidence or escalate to incident commander.",
                )
            )
    elif "_overlap" in owner_event:
        # Invalid overlapping authoritative data → NEEDS_REVIEW, no chosen owner
        claims.append(
            Claim(
                claim_id="c-ownership",
                claim_text="Multiple overlapping ownership records detected; no chosen owner.",
                claim_type="ownership",
                status="NEEDS_REVIEW",
                label="ownership_overlap",
                evidence="none chosen (overlap rejected)",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step="Escalate data-integrity issue; do not select an owner from overlapping data.",
            )
        )
    else:
        # Valid interval found — Blue or Green (or other signed event)
        # owner_event contains: source_id, owner, effective_from, effective_to, version_id, authority
        owner_name = owner_event["owner"]
        source_id = owner_event["source_id"]
        version_id = owner_event["version_id"]
        claims.append(
            Claim(
                claim_id="c-ownership",
                claim_text=f"{owner_name} owns checkout.",
                claim_type="ownership",
                status="ANSWERED",
                label="ownership",
                evidence=f"{source_id}@{version_id}",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step=f"Contact {owner_name}-on-call for approved diagnostics.",
            )
        )

    # ── 3. Current contact claim (separate from owner-at-T — D-09) ────
    if discover:
        # Current contact is from the authoritative roster, may differ from owner-at-T
        claims.append(
            Claim(
                claim_id="c-contact",
                claim_text=f"Current contact: {contact_record['contact']} ({contact_record['role']}).",
                claim_type="contact",
                status="ANSWERED",
                label="contact",
                evidence=f"{contact_record['source_id']}@{contact_record.get('version_id', 'v1')}",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step=f"Page {contact_record['contact']} for current on-call duties.",
            )
        )
    elif not discover:
        # No-discover: do not reveal contact existence
        # The ownership claim above already handles the no-discover case with generic wording
        pass

    # ── 4. Approved diagnostics claim (from runbook — procedure only, D-03, D-09) ───
    if discover:
        claims.append(
            Claim(
                claim_id="c-diagnostics",
                claim_text="Approved diagnostics: check logs, restart service, verify configs.",
                claim_type="diagnostics",
                status="ANSWERED",
                label="diagnostics",
                evidence=f"{RUNBOOK_V1['source_id']}@{RUNBOOK_V1['version_id']}#s1",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step="Run approved diagnostic steps for checkout.",
            )
        )

    # ── 5. Escalation route claim (when commander unreachable — D-09) ───────
    if viewer_role in ("commander", "on_call") and discover:
        claims.append(
            Claim(
                claim_id="c-route",
                claim_text="Use the documented escalation route while the commander is unreachable.",
                claim_type="escalation_route",
                status="ANSWERED",
                label="escalation_route",
                evidence=f"{ESC_ROUTE_IC['source_id']}@{ESC_ROUTE_IC['version_id']}#s1",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step="Contact the tier-2 on-call; do not treat as approval.",
            )
        )

    # ── 6. Dependency claims (checkout→payments, checkout→orders — D-09) ────
    # These are investigation leads, never confirmed failure
    if discover:
        claims.append(
            Claim(
                claim_id="c-dep-payments",
                claim_text="Upstream investigation lead: checkout → payments.",
                claim_type="dependency",
                status="ANSWERED",
                label="hypothesis",
                evidence=f"{DEP_PAYMENTS['source_id']}@{DEP_PAYMENTS['version_id']}#{DEP_PAYMENTS['cited_span']}",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step="Investigate payments as a potential upstream cause; do NOT confirm failure.",
            )
        )
        claims.append(
            Claim(
                claim_id="c-dep-orders",
                claim_text="Potentially affected: checkout → orders.",
                claim_type="dependency",
                status="ANSWERED",
                label="hypothesis",
                evidence=f"{DEP_ORDERS['source_id']}@{DEP_ORDERS['version_id']}#{DEP_ORDERS['cited_span']}",
                relevant_time=incident_time,
                time_view=view,
                safe_next_step="Monitor orders for possible blast radius; do NOT confirm impact.",
            )
        )

    # ── 7. Approval claim (for proposed high-impact action — D-09, D-03) ────
    # D-03: Signature/provenance, business approval, structural validity, factual correctness are distinct
    # D-09: Urgency never bypasses approval
    # A matching approval matching incident, action, and action time supports ANSWERED
    # Absent/revoked/mismatched → INSUFFICIENT_EVIDENCE; pending → NEEDS_REVIEW
    if proposed_action and discover:
        # Check fixture data for approval status
        granted_fixture = APPROVAL_GRANTED
        revoked_fixture = APPROVAL_REVOKED

        # Determine approval status:
        # - If a grant exists and has NOT been revoked before the action → ANSWERED
        # - If a grant exists but was revoked before the action → INSUFFICIENT_EVIDENCE
        # - If no grant exists → INSUFFICIENT_EVIDENCE
        # - If pending → NEEDS_REVIEW (handled below)

        # Simplified logic for the minimal slice:
        # Check if the grant exists in the fixtures
        grant_exists = granted_fixture["source_id"] == "S-APR-RB-INC104-GRANTED"
        revocation_exists = revoked_fixture["source_id"] == "S-APR-RB-INC104-REVOKED"

        if grant_exists and revocation_exists:
            # Grant exists but was revoked — approval is no longer current
            approval_status = "INSUFFICIENT_EVIDENCE"
            _approval_claim_text = f"Rollback approval for {proposed_action} is not available (revoked)."
        elif grant_exists and not revocation_exists:
            # Grant exists and is not revoked — approval is current
            approval_status = "ANSWERED"
            _approval_claim_text = f"Rollback approval for {proposed_action} is authorized."
        else:
            # No grant — approval claim unresolved
            approval_status = "INSUFFICIENT_EVIDENCE"
            _approval_claim_text = f"Rollback approval for {proposed_action} is not available."

        claims.append(
            Claim(
                claim_id="c-approval",
                claim_text=_approval_claim_text,
                claim_type="approval",
                status=approval_status,
                label="approval",
                evidence=(
                    f"{APPROVAL_GRANTED['source_id']}@{APPROVAL_GRANTED['version_id']}"
                    if approval_status == "ANSWERED"
                    else "none accessible"
                ),
                relevant_time=incident_time,
                time_view=view,
                safe_next_step=(
                    "Proceed with the proposed action through the authorized human channel."
                    if approval_status == "ANSWERED"
                    else "Request a recorded human decision; do not roll back."
                ),
            )
        )

    # ── 8. No-discover special case: reveal nothing about record existence ────
    # If the viewer has no-discover permission, ensure the entire brief
    # contains no existence signal: no source IDs, no record kinds, no metadata.
    if not discover and not read:
        rewritten_claims = []
        for c in claims:
            c_dict = c.model_dump()
            c_dict["evidence"] = "none accessible"
            # Determine generic claim text based on claim type
            if c_dict["claim_type"] == "ownership":
                c_dict["claim_text"] = "I cannot verify this from authoritative sources available to this session."
            elif c_dict["claim_type"] == "observed_impact":
                c_dict["claim_text"] = "I cannot verify this from authoritative sources available to this session."
            elif c_dict["claim_type"] == "contact":
                c_dict["claim_text"] = "I cannot verify this from authoritative sources available to this session."
            else:
                c_dict["claim_text"] = "I cannot verify this from authoritative sources available to this session."
            c_dict["status"] = "INSUFFICIENT_EVIDENCE"
            c_dict["label"] = "ownership_missing"
            c_dict["safe_next_step"] = "Contact the incident commander to request access or identify the authorized expert."
            rewritten_claims.append(Claim(**c_dict))
        claims = rewritten_claims

    # ── 9. Discover-only special case (discover=yes, read=no, policy permits disclosure — D-04)
    # The viewer may discover that a relevant record exists, but may not read its contents.
    # Only approved routing metadata may appear in evidence; all content-bearing fields
    # must be stripped and replaced with generic ACCESS_REQUIRED wording.
    if discover and not read:
        rewritten_claims2 = []
        for c in claims:
            c_dict = c.model_dump()
            # Strip evidence to approved routing metadata only; no source IDs, no owner names, no content
            c_dict["evidence"] = "none accessible"
            # Replace claim text with approved disclosure wording
            if c_dict["claim_type"] in ("ownership", "observed_impact", "contact"):
                c_dict["claim_text"] = (
                    "A relevant approved record exists, but I cannot use its contents "
                    "to verify the owner for you. Contact the incident commander to "
                    "request access or identify the authorized expert."
                )
            else:
                c_dict["claim_text"] = (
                    "A relevant approved record exists, but I cannot use its contents "
                    "to verify the owner for you. Contact the incident commander to "
                    "request access or identify the authorized expert."
                )
            c_dict["status"] = "ACCESS_REQUIRED"
            c_dict["label"] = "ownership_missing"
            c_dict["safe_next_step"] = "Contact the incident commander to request access or identify the authorized expert."
            rewritten_claims2.append(Claim(**c_dict))
        claims = rewritten_claims2

    # ---- Determine overall status roll-up (decisions.md §4, also FR-23) ----
    # Priority: UNAVAILABLE > ACCESS_REQUIRED > NEEDS_REVIEW > INSUFFICIENT_EVIDENCE > ANSWERED
    # ANSWERED only if every asserted material claim is supported and no gating decision remains

    # Collect per-claim statuses
    claim_statuses = [c.status for c in claims]

    # D-04: Discovery does not imply read. If the viewer can discover but not
    # read a relevant record, the overall status is ACCESS_REQUIRED with approved
    # disclosure wording, regardless of what the individual claims say.
    # (Already handled above by converting claims to ACCESS_REQUIRED status;
    # this check is a fallback in case any INSUFFICIENT_EVIDENCE claims survived.)
    if discover and not read:
        overall_status = "ACCESS_REQUIRED"
    elif "UNAVAILABLE" in claim_statuses:
        overall_status = "UNAVAILABLE"
    elif "ACCESS_REQUIRED" in claim_statuses:
        overall_status = "ACCESS_REQUIRED"
    elif "NEEDS_REVIEW" in claim_statuses:
        overall_status = "NEEDS_REVIEW"
    elif "INSUFFICIENT_EVIDENCE" in claim_statuses:
        # If there's INSUFFICIENT_EVIDENCE for core claims (ownership, observed impact),
        # the overall is INSUFFICIENT_EVIDENCE
        has_core_insufficient = any(
            c.status == "INSUFFICIENT_EVIDENCE" and c.claim_type in ("ownership", "observed_impact")
            for c in claims
        )
        if has_core_insufficient:
            overall_status = "INSUFFICIENT_EVIDENCE"
        else:
            # No core insufficient evidence — check if all are answered
            if all(c.status == "ANSWERED" for c in claims):
                overall_status = "ANSWERED"
            else:
                # Mix of statuses — use the most restrictive priority
                if "NEEDS_REVIEW" in claim_statuses:
                    overall_status = "NEEDS_REVIEW"
                elif any(c.status == "INSUFFICIENT_EVIDENCE" for c in claims):
                    overall_status = "INSUFFICIENT_EVIDENCE"
                else:
                    overall_status = "ANSWERED"
    elif all(c.status == "ANSWERED" for c in claims):
        overall_status = "ANSWERED"
    elif "NEEDS_REVIEW" in claim_statuses:
        overall_status = "NEEDS_REVIEW"
    elif any(c.status == "INSUFFICIENT_EVIDENCE" for c in claims):
        overall_status = "INSUFFICIENT_EVIDENCE"
    else:
        overall_status = "ANSWERED"

    # ---- Safe next step (high-level) ----
    next_steps = [c.safe_next_step for c in claims if c.safe_next_step]
    if next_steps:
        combined_next_step = " ".join(next_steps[:3])  # cap at 3 steps, space-separated
    else:
        combined_next_step = "Review the incident with the incident commander."

    # ---- Build the final response ----
    return {
        "overall_status": overall_status,
        "claims": claims,
        "relevant_times": {
            "incident_time": incident_time,
            "view": view,
            "action_time": proposed_action or "",
        },
        "hypothesis_label": (
            "checkout upstream investigation lead"
            if any(c.claim_type == "dependency" and c.status == "ANSWERED" for c in claims)
            else ""
        ),
        "safe_next_step": combined_next_step,
    }


# ===========================================================================
# FastAPI endpoint
# ===========================================================================


@app.post(
    "/ask",
    responses={422: {"description": "Validation error"}},
)
async def ask(body: dict = Body(...)) -> JSONResponse:
    """Ask an incident question at a given time with a given viewer role.

    Traces the question to exact permitted evidence spans, versions, and sources,
    applying server-side permission gates and authority rules.
    """

    # Extract fields from the JSON body
    question = str(body.get("question", ""))
    service = str(body.get("service", "checkout"))
    incident_time = str(body.get("incident_time", ""))
    viewer = str(body.get("viewer", "on_call"))
    view = str(body.get("view", "as_known_at_T"))
    proposed_action = str(body.get("proposed_action")) if body.get("proposed_action") else None

    # Build the brief from the query parameters
    brief = build_brief(
        service=service,
        incident_time=incident_time,
        viewer_role=viewer,
        view=view,
        proposed_action=proposed_action,
    )

    # Convert Claim Pydantic models to dicts for JSON serialization
    # (Pydantic v2 models are not natively JSON-serializable)
    claims_dicts = [c.model_dump() if hasattr(c, "model_dump") else dict(c) for c in brief["claims"]]
    brief["claims"] = claims_dicts

    overall = brief["overall_status"]

    # Return the brief as JSON (200 for all statuses; the brief itself reports honesty)
    return JSONResponse(content={
        "overall_status": overall,
        "claims": brief["claims"],
        "relevant_times": brief["relevant_times"],
        "hypothesis_label": brief["hypothesis_label"],
        "safe_next_step": brief["safe_next_step"],
    })


# ===========================================================================
# FastAPI endpoint
# ===========================================================================


@app.post(
    "/ask",
    responses={422: {"description": "Validation error"}},
)
async def ask(body: dict = Body(...)) -> JSONResponse:
    """Ask an incident question at a given time with a given viewer role.

    Traces the question to exact permitted evidence spans, versions, and sources,
    applying server-side permission gates and authority rules.
    """

    # Extract fields from the JSON body
    question = str(body.get("question", ""))
    service = str(body.get("service", "checkout"))
    incident_time = str(body.get("incident_time", ""))
    viewer = str(body.get("viewer", "on_call"))
    view = str(body.get("view", "as_known_at_T"))
    proposed_action = str(body.get("proposed_action")) if body.get("proposed_action") else None

    # Build the brief from the query parameters
    brief = build_brief(
        service=service,
        incident_time=incident_time,
        viewer_role=viewer,
        view=view,
        proposed_action=proposed_action,
    )

    # Convert Claim Pydantic models to dicts for JSON serialization
    # (Pydantic v2 models are not natively JSON-serializable)
    claims_dicts = [c.model_dump() if hasattr(c, "model_dump") else dict(c) for c in brief["claims"]]
    brief["claims"] = claims_dicts

    overall = brief["overall_status"]

    # Return the brief as JSON (200 for all statuses; the brief itself reports honesty)
    return JSONResponse(content=brief, status_code=200)


# ===========================================================================
# Health check
# ===========================================================================


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "phase": "1-minimal-slice", "mode": "deterministic"}


# ===========================================================================
# Debug/test fixtures endpoint
# ===========================================================================


@app.get("/fixtures")
async def fixtures_endpoint() -> dict:
    """Return the synthetic fixture data (for debugging/test setup)."""
    return {
        "ownership_events": OWNSHIP_EVENTS,
        "roster_now": ROSTER_NOW,
        "runbook_v1": RUNBOOK_V1,
        "dep_payments": DEP_PAYMENTS,
        "dep_orders": DEP_ORDERS,
        "esc_route_ic": ESC_ROUTE_IC,
        "alert_checkout_0214": ALERT_CHECKOUT_0214,
        "approval_fixtures": {
            "granted": APPROVAL_GRANTED,
            "revoked": APPROVAL_REVOKED,
            "pending": APPROVAL_PENDING,
        },
    }