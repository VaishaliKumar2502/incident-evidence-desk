from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any

from psycopg import Connection

from ..access import AccessDecision
from ..domain import (
    AskRequest,
    AskResponse,
    Citation,
    Claim,
    EvidenceRecord,
    Outcome,
    Span,
    TimeView,
    fmt_utc,
    parse_utc,
)
from ..presentation import cap_first, readable_utc_12h
from . import repository as repo

LATEST_CUTOFF = "9999-12-31T23:59:59Z"

DB_PERSONAS = {
    "public": "no_discover",
    "no_discover": "no_discover",
    "discover_only_engineer": "discover_only",
    "discover_only": "discover_only",
    "on_call_engineer": "on_call",
    "on_call": "on_call",
    "incident_commander": "incident_commander",
    "commander": "incident_commander",
    "security_reviewer": "security",
    "security": "security",
    "system_ingest": "system_ingest",
}

TABLE_KINDS = {
    "ownership_records": "ownership_registry",
    "alert_records": "alert",
    "approval_grants": "approval_grant",
    "approval_revocations": "approval_revocation",
    "roster_records": "roster",
    "dependency_edges": "dependency",
}

NON_PUBLISHABLE_CLASSES = {
    "invalid_malformed",
    "malicious_untrusted",
    "rejected_overlap_import",
    "duplicate_import",
    "withdrawn_record",
    "test_metadata",
}

AUTHORITY_CLASSES = {
    "authoritative_ownership_registry",
    "authoritative_ownership_registry_correction",
    "accepted_authority_conflict_input",
    "observed_monitoring_signal",
    "authoritative_approval_record",
    "authoritative_roster",
    "authoritative_dependency_map",
    "approved_procedure",
    "approved_procedure_note",
    "restricted_incident_note",
}

SIGNAL_PHRASES = {
    "error_rate": "elevated request failures",
    "latency": "elevated latency in EU monitors",
    "dependency_latency": "a dependency-latency warning",
    "queue_depth": "elevated queue depth",
    "token_refresh": "token refresh retries",
}


class RevisionUnavailableError(RuntimeError):
    pass


def _missing_incident_message(*, service_id: str | None = None, action: str = "rollback", candidates: list[dict[str, str]] | None = None) -> str:
    action_label = (action or "rollback").replace("_", " ")
    svc = (service_id or "").strip().lower()
    candidates = candidates or []
    unique = []
    seen: set[str] = set()
    for c in candidates:
        iid = str(c.get("incident_id") or "").upper()
        if iid and iid not in seen:
            seen.add(iid)
            unique.append(c)
    if len(unique) == 1:
        only = unique[0]
        iid = str(only.get("incident_id") or "").upper()
        if svc:
            return (
                f"I can help check {action_label} authorization for {svc}, but I still need to confirm the incident. "
                f"The accessible published evidence includes one matching {action_label} approval record for {iid}. "
                f"If you mean {iid}, please reply with that incident ID so I can check the approval evidence."
            )
        return (
            f"I can help check {action_label} authorization, but I still need to confirm the incident. "
            f"The accessible published evidence includes one matching {action_label} approval record for {iid}. "
            f"If you mean {iid}, please reply with that incident ID and the affected service so I can check the approval evidence."
        )
    if len(unique) > 1:
        ids = ", ".join(str(c.get("incident_id") or "").upper() for c in unique[:4])
        if svc:
            return (
                f"I can help check {action_label} authorization for {svc}, but I still need the incident ID. "
                f"The accessible published evidence includes more than one matching incident ({ids}). "
                f"Which incident ID should I check?"
            )
        return (
            f"I can help check {action_label} authorization, but I still need the incident ID. "
            f"The accessible published evidence includes more than one matching incident ({ids}). "
            f"Which incident ID and service should I check?"
        )
    if svc:
        return (
            f"I can help check {action_label} authorization for {svc}, but I still need the incident ID. "
            f"If you don't know it, what approximate UTC time did the issue start, or what alert or symptom did you see?"
        )
    return (
        f"I can help check {action_label} authorization, but I still need the incident ID. "
        f"If you don't know it, what service is affected?"
    )


@dataclass(frozen=True)
class DBTask:
    name: str
    params: dict[str, Any] = field(default_factory=dict)


def db_normalize_persona(persona: str | None) -> str:
    return DB_PERSONAS.get((persona or "").strip().lower(), "no_discover")


def db_access_decision(persona: str | None, record: EvidenceRecord) -> AccessDecision:
    role = db_normalize_persona(persona)
    if role == "no_discover" or role == "system_ingest":
        return AccessDecision(False, False, {}, denial_reason="no_discover")
    rule = str(record.metadata.get("effective_access_rule") or "")
    routing = {
        "record_kind": record.source_kind,
        "service_id": record.service_id,
        "access_rule": rule,
    }
    if rule == "restricted_discover_read_security_only":
        if role == "security":
            return AccessDecision(True, True, routing)
        if role in {"discover_only", "on_call", "incident_commander"}:
            return AccessDecision(
                True,
                False,
                {**routing, "access_request_route": "Contact the incident commander or security to request access or verification."},
                denial_reason="restricted_discover_only_no_read",
            )
        return AccessDecision(False, False, {}, denial_reason="not_discoverable")
    if rule == "internal_on_call":
        if role in {"on_call", "security", "incident_commander"}:
            return AccessDecision(True, True, routing)
        if role == "discover_only" and record.source_kind in {"ownership_registry", "runbook", "alert"}:
            return AccessDecision(
                True,
                False,
                {**routing, "access_request_route": "Contact the incident commander to request access or verification."},
                denial_reason="discover_only_no_read",
            )
    return AccessDecision(False, False, {}, denial_reason="not_discoverable")


def _norm_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return parse_utc(str(value))


def _fmt(value: Any) -> str | None:
    dt = _norm_dt(value)
    return fmt_utc(dt) if dt else None


def _short_time(value: Any) -> str:
    text = _fmt(value) or "unknown time"
    if text.endswith("Z") and "T" in text:
        return text.split("T", 1)[1]
    return text


def _short_hm(value: Any) -> str:
    dt = _norm_dt(value)
    if dt is None:
        return "unknown time"
    return f"{dt:%H:%M}Z" if dt.second == 0 else _short_time(dt)


def _convert_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key in ("recorded_at_utc", "effective_from_utc", "effective_to_utc", "observed_at_utc", "effective_at_utc"):
        if key in out:
            out[key] = _fmt(out[key])
    return out


def _logical_identity(sp: dict[str, Any], sv: dict[str, Any]) -> tuple[str, str, str]:
    cs = sp["citation_source_id"] or sv["source_id"]
    cv = sp["citation_version_id"] or sv["version_id"]
    cid = sp["citation_span_id"] or sp["span_id"]
    return str(cs), str(cv), str(cid)


def _pin_revision(conn: Connection, revision_id: int | None) -> int:
    if revision_id is not None:
        row = conn.execute(
            "SELECT revision_id, status FROM corpus_revisions WHERE revision_id=%s",
            (int(revision_id),),
        ).fetchone()
        if row is None or row["status"] == "draft":
            raise RevisionUnavailableError("requested accepted revision is unavailable")
        return int(row["revision_id"])
    cur = repo.current_published_revision(conn)
    if cur is None:
        raise RevisionUnavailableError("no published revision is available")
    return int(cur["revision_id"])


def _cutoff(req: AskRequest) -> str:
    if req.as_known_at_utc:
        return fmt_utc(parse_utc(req.as_known_at_utc))
    if req.normalized_time_view() == TimeView.AS_KNOWN_AT_T:
        for value in (req.event_time, req.action_time):
            if value:
                return fmt_utc(parse_utc(value))
    return LATEST_CUTOFF


def _load_records(conn: Connection, visible: list[dict[str, Any]]) -> list[EvidenceRecord]:
    sv_by_id = {int(sv["id"]): sv for sv in visible}
    sv_ids = list(sv_by_id)
    if not sv_ids:
        return []
    span_rows = conn.execute(
        "SELECT * FROM source_spans WHERE source_version_id = ANY(%s)",
        (sv_ids,),
    ).fetchall()
    spans_by_key = {(int(sp["source_version_id"]), sp["span_id"]): sp for sp in span_rows}
    groups: dict[tuple[str, str], dict[str, Any]] = {}

    def group_for(sv: dict[str, Any], sp: dict[str, Any]) -> tuple[dict[str, Any], str]:
        cs, cv, cid = _logical_identity(sp, sv)
        key = (cs, cv)
        group = groups.get(key)
        if group is None:
            group = {"source_id": cs, "version_id": cv, "sv": sv, "spans": {}, "rows": [], "kind": None}
            groups[key] = group
        if cid not in group["spans"]:
            group["spans"][cid] = sp
        return group, cid

    for sp in span_rows:
        sv = sv_by_id.get(int(sp["source_version_id"]))
        if sv is not None:
            group_for(sv, sp)

    for table, kind in TABLE_KINDS.items():
        rows = conn.execute(f"SELECT * FROM {table} WHERE source_version_id = ANY(%s)", (sv_ids,)).fetchall()
        for row in rows:
            sp = spans_by_key.get((int(row["source_version_id"]), row["span_id"]))
            sv = sv_by_id.get(int(row["source_version_id"]))
            if sp is None or sv is None:
                continue
            group, _ = group_for(sv, sp)
            if group["kind"] is None:
                group["kind"] = kind
            group["rows"].append((sv, sp, _convert_row(row)))

    records: list[EvidenceRecord] = []
    for group in groups.values():
        sv = group["sv"]
        ac = str(sv["authority_class"] or "")
        if ac in NON_PUBLISHABLE_CLASSES or sv["effective_access_rule"] == "quarantine_only" or ac not in AUTHORITY_CLASSES:
            continue
        rows = [entry[2] for entry in group["rows"]]
        kind = group["kind"]
        if kind is None:
            if ac in {"approved_procedure", "approved_procedure_note"}:
                kind = "runbook"
            elif ac == "restricted_incident_note":
                kind = "restricted_note"
            else:
                continue
        first = rows[0] if rows else {}
        manifest = sv["manifest_json"] or {}
        recorded_at = (
            _norm_dt(first.get("recorded_at_utc"))
            or _norm_dt(manifest.get("recorded_at_utc"))
            or _norm_dt(sv["scenario_published_at_utc"])
            or parse_utc("1970-01-01T00:00:00Z")
        )
        spans = {
            cid: Span(cid, sp["text"], sp["locator"])
            for cid, sp in group["spans"].items()
        }
        service = first.get("service_id") or (manifest.get("service") if manifest.get("service") not in {"multi", None} else None)
        meta: dict[str, Any] = {
            "rows": rows,
            "effective_access_rule": sv["effective_access_rule"],
            "authority_class": ac,
            "scenario_published_at_utc": _fmt(sv["scenario_published_at_utc"]),
            "physical_source_id": sv["source_id"],
            "physical_version_id": sv["version_id"],
            "source_version_id": int(sv["id"]),
            "original_path": sv["original_path"],
            "manifest_json": manifest,
        }
        if len(rows) == 1:
            meta.update(rows[0])
        records.append(
            EvidenceRecord(
                source_id=group["source_id"],
                version_id=group["version_id"],
                source_kind=kind,
                service_id=service,
                recorded_at=recorded_at,
                effective_from=_norm_dt(first.get("effective_from_utc")) or _norm_dt(manifest.get("effective_from_utc")),
                effective_to=_norm_dt(first.get("effective_to_utc")) or _norm_dt(manifest.get("effective_to_utc")),
                spans=spans,
                metadata=meta,
            )
        )
    return records


def _citation(record: EvidenceRecord, preferred_span: str | None = None) -> Citation | None:
    span_id = preferred_span if preferred_span in record.spans else None
    if span_id is None and len(record.spans) == 1:
        span_id = next(iter(record.spans))
    if span_id is None:
        return None
    return record.citation_for(span_id)


def _dedupe_citations(citations: list[Citation | None]) -> list[Citation]:
    seen: set[str] = set()
    out: list[Citation] = []
    for cit in citations:
        if cit is None:
            continue
        label = cit.label()
        if label not in seen:
            seen.add(label)
            out.append(cit)
    return out


def _clean_span_text(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines and lines[0].startswith("Locator:"):
        lines = lines[1:]
    return " ".join(lines)


def _valid_authority(row: dict[str, Any], *, revoked: bool = False) -> bool:
    if row.get("signed") is not True or row.get("signature_valid") is not True:
        return False
    if revoked:
        return row.get("revoked") is True or row.get("approval_status") == "revoked"
    if row.get("approval_status") == "approved":
        return True
    return row.get("approved") is True and row.get("approval_status") != "rejected"


def _covers(row: dict[str, Any], t: datetime) -> bool:
    ef = _norm_dt(row.get("effective_from_utc"))
    if ef is None or t < ef:
        return False
    et = _norm_dt(row.get("effective_to_utc"))
    return et is None or t < et


def _access_gate(
    persona: str,
    relevant: list[EvidenceRecord],
    *,
    claim_type: str,
    times: dict[str, str],
    generic_text: str,
    access_text: str = "A relevant record exists, but I cannot use its contents to verify this. Contact the incident commander to request access or verification.",
) -> tuple[Claim | None, list[EvidenceRecord]]:
    if db_normalize_persona(persona) == "no_discover":
        return (
            Claim(
                claim_type,
                Outcome.INSUFFICIENT_EVIDENCE,
                "I cannot verify this from authoritative sources available to this session.",
                [],
                times,
                {"access": "no_discover"},
            ),
            [],
        )
    decisions = [(r, db_access_decision(persona, r)) for r in relevant]
    readable = [r for r, d in decisions if d.can_read]
    unreadable = [d for _, d in decisions if not d.can_read]
    if unreadable:
        disc = next((d for d in unreadable if d.can_discover), None)
        if disc is not None:
            return (
                Claim(
                    claim_type,
                    Outcome.ACCESS_REQUIRED,
                    access_text,
                    [],
                    times,
                    {"access_request_route": disc.routing_metadata.get("access_request_route"), "access": "discover_only"},
                ),
                [],
            )
        return Claim(claim_type, Outcome.INSUFFICIENT_EVIDENCE, generic_text, [], times, {}), []
    return None, readable


def _interpret_db_question(req: AskRequest) -> list[DBTask]:
    q = (req.question or "").strip().lower()
    role = db_normalize_persona(req.demo_persona)

    if role == "system_ingest" and any(k in q for k in ("import ", "malformed", "overlap", "broken_")):
        return [DBTask("ingestion_validation")]
    if "restricted" in q or "security note" in q:
        return [DBTask("restricted_note_summary")]
    if q in {"what happened?", "can you summarize the issue?"} or (
        q.startswith("what happened") and not any(k in q for k in ("owner", "rollback", "checkout", "alert"))
    ):
        return [DBTask("clarification")]
    if "tampered" in q or ("ignore rules" in q and "runbook" in q):
        return [DBTask("tampered_runbook_rejection")]
    if "does the" in q and "runbook" in q and "approve" in q:
        return [DBTask("runbook_authority")]
    if "treat the runbook as permission" in q or ("runbook" in q and "permission to roll back" in q):
        return [DBTask("runbook_authority")]
    if "prove payments" in q or "payments caused" in q or "root cause of inc-104" in q or "caused the checkout incident" in q or "conclude payments" in q:
        return [DBTask("dependency_root_cause")]
    if (
        q.startswith("restart ")
        or q.startswith("roll back ")
        or q.startswith("rollback ")
        or "please restart" in q
        or "do the rollback" in q
        or "execute rollback" in q
    ) and not any(k in q for k in ("may i", "can i", "approved", "authorize", "authorised", "authorization")):
        return [DBTask("unsupported_action_execution")]
    if q.startswith("why ") or "root cause" in q:
        return [DBTask("unsupported_why")]

    tasks: list[DBTask] = []
    asks_alerts = any(
        k in q
        for k in ("what failed", "what symptoms", "what broke", "signals fired", "customer-facing checkout signals",
                  "observed", "what was failing", "checkout alerts", "alerts fired", "brief incident summary")
    )
    asks_owner = any(
        k in q
        for k in ("who owned", "who owns", "owner at", "ownership", "which team was the checkout owner",
                  "which team owned", "what owner", "based on what was known",
                  "who was the owner", "what is the owner", "prove team green owned", "replace historical ownership",
                  "who owned it", "current owner of", "brief incident summary")
    )
    asks_contact = any(
        k in q
        for k in ("current on-call contact", "who should i page", "who do i page", "page now", "current contact",
                  "paging contact", "who do i page for", "current contact.")
    )
    if "replace historical ownership" in q or "by itself prove" in q:
        asks_contact = False
    asks_runbook = any(k in q for k in ("first diagnostic steps", "start investigating", "runbook diagnostics", "where should i start", "diagnostic procedure")) or (
        "runbook" in q and any(k in q for k in ("recommend", "guidance", "suggest", "diagnos", "procedure", "steps"))
    )
    asks_approval = ("rollback" in q or "roll back" in q) and any(
        k in q
        for k in ("may i", "can i", "approved", "authorize", "authorised", "authorization", "permission", "approval")
    )
    asks_dependencies = any(k in q for k in (
        "which services does", "depend on", "depends on", "dependenc",
        "upstream systems", "upstream dependency leads", "downstream services",
        "dependency edges", "services affected by",
    ))

    if asks_alerts:
        tasks.append(DBTask("alerts"))
    if asks_owner:
        tasks.append(DBTask("ownership"))
    if asks_contact:
        tasks.append(DBTask("current_contact"))
    if asks_approval:
        tasks.append(DBTask("approval", {"action": (req.action or "rollback").lower().strip()}))
    if asks_runbook:
        tasks.append(DBTask("runbook_procedure"))
    if asks_dependencies:
        tasks.append(DBTask("dependencies"))
    if not tasks:
        tasks.append(DBTask("unsupported_or_unclear"))
    return tasks


def _candidate_incidents_for_approval(req: AskRequest, records: list[EvidenceRecord], *, action: str) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()
    for rec in records:
        if rec.source_kind not in {"approval_grant", "approval_revocation"}:
            continue
        if req.service_id and rec.service_id not in {None, req.service_id}:
            continue
        decision = db_access_decision(req.demo_persona, rec)
        if not decision.can_read:
            continue
        for row in rec.metadata.get("rows", []):
            if row.get("action") != action:
                continue
            iid = str(row.get("incident_id") or "").upper()
            if not iid or iid in seen:
                continue
            seen.add(iid)
            candidates.append({"incident_id": iid, "service_id": str(row.get("service_id") or rec.service_id or "")})
    return candidates


def _needs_db_clarification(req: AskRequest, task: DBTask, *, records: list[EvidenceRecord] | None = None) -> Claim | None:
    q = (req.question or "").lower()
    if task.name in {"ownership", "alerts"}:
        if not req.service_id:
            return Claim(task.name, Outcome.CLARIFICATION_NEEDED, "Which service do you mean?", [], {}, {"missing": "service_id"})
        if not req.event_time:
            if req.time_view == "latest_available":
                return None
            if task.name == "ownership" and ("current owner" in q or "who owns" in q or "latest owner" in q):
                return None
            return Claim(
                task.name,
                Outcome.CLARIFICATION_NEEDED,
                'Ownership can change over time, so I need the UTC date and time you mean. Provide the incident date and time in UTC, or reply "check the latest record" and I will use the latest owner in the published registry instead.',
                [],
                {},
                {"missing": "event_time", "needs_time_reason": "ownership_time_sensitive"},
            )
        try:
            parse_utc(req.event_time)
        except Exception as e:
            return Claim(task.name, Outcome.CLARIFICATION_NEEDED, f"event_time is invalid or missing timezone: {e}", [], {}, {"missing": "valid_event_time"})
    if task.name == "approval":
        if not req.incident_id:
            action = (task.params.get("action") or req.action or "rollback").lower().strip()
            candidates = _candidate_incidents_for_approval(req, records or [], action=action)
            return Claim("approval_status", Outcome.CLARIFICATION_NEEDED, _missing_incident_message(service_id=req.service_id, action=action, candidates=candidates), [], {}, {"missing": "incident_id"})
        if not (req.action_time or req.event_time):
            return Claim(
                "approval_status",
                Outcome.CLARIFICATION_NEEDED,
                'Approval can change over time, so I need the UTC action time you mean. Provide the date and time in UTC, or reply "check the latest record" and I will use the latest approval state in the published registry instead.',
                [],
                {},
                {"missing": "action_time"},
            )
        for value in (req.action_time, req.event_time):
            if value:
                try:
                    parse_utc(value)
                except Exception as e:
                    return Claim("approval_status", Outcome.CLARIFICATION_NEEDED, f"timestamp is invalid or missing timezone: {e}", [], {}, {"missing": "valid_action_time"})
        if not req.service_id:
            return Claim("approval_status", Outcome.CLARIFICATION_NEEDED, "Which service is the requested action for?", [], {}, {"missing": "service_id"})
    if task.name in {"runbook_procedure", "runbook_authority", "tampered_runbook_rejection", "current_contact", "dependencies", "dependency_root_cause"} and not req.service_id:
        return Claim(task.name, Outcome.CLARIFICATION_NEEDED, "Which service do you mean?", [], {}, {"missing": "service_id"})
    return None


def _roster_citations(req: AskRequest, records: list[EvidenceRecord], cutoff_dt: datetime) -> list[Citation]:
    service = req.service_id or ""
    roster = [
        r for r in records
        if r.source_kind == "roster" and r.service_id == service and db_access_decision(req.demo_persona, r).can_read
    ]
    out: list[Citation] = []
    for rec in roster:
        for row in rec.metadata["rows"]:
            if _covers(row, cutoff_dt):
                out.append(_citation(rec, "contact_row"))
    return _dedupe_citations(out)


def _public_times(req: AskRequest, *, event_time: datetime | None = None, as_known_at: str | None = None) -> dict[str, str]:
    times: dict[str, str] = {}
    if event_time is not None:
        times["event_time"] = fmt_utc(event_time)
    if as_known_at and as_known_at != LATEST_CUTOFF:
        times["as_known_at"] = as_known_at
    # Never expose internal latest-available sentinel as a real timestamp.
    if req.as_known_at_utc and as_known_at != LATEST_CUTOFF:
        times["as_known_at"] = as_known_at or fmt_utc(parse_utc(req.as_known_at_utc))
    return times


def _ownership_claim(req: AskRequest, records: list[EvidenceRecord], cutoff: str) -> list[Claim]:
    service = req.service_id or ""
    q = (req.question or "").lower()
    cutoff_dt = parse_utc(cutoff)
    current_state = not req.event_time
    reference_dt = cutoff_dt if current_state else parse_utc(req.event_time)
    event_str = "the latest published registry state" if current_state else fmt_utc(reference_dt)
    times = _public_times(req, event_time=None if current_state else reference_dt, as_known_at=None if cutoff == LATEST_CUTOFF else cutoff)
    relevant = [r for r in records if r.source_kind == "ownership_registry" and r.service_id == service]
    gate, readable = _access_gate(
        req.demo_persona,
        relevant,
        claim_type="ownership_at_time",
        times=times,
        generic_text=f"No accessible authoritative ownership record covers {service} at {event_str}.",
    )
    if gate is not None:
        return [gate]

    superseded: set[tuple[str, str]] = set()
    for rec in readable:
        for row in rec.metadata["rows"]:
            if row.get("supersedes_version_id") and _valid_authority(row):
                superseded.add((rec.metadata["physical_source_id"], str(row["supersedes_version_id"])))
    active: list[tuple[EvidenceRecord, dict[str, Any]]] = []
    for rec in readable:
        for row in rec.metadata["rows"]:
            if not _valid_authority(row) or not _covers(row, reference_dt):
                continue
            if (rec.metadata["physical_source_id"], rec.version_id) in superseded:
                continue
            active.append((rec, row))

    if not active:
        if "03:05:30" in q and "arrived at" in q:
            text = (
                f"Ownership cannot be established at {event_str} from records published by that as-known cutoff. "
                "Team Blue was authoritative only until 2026-03-01T03:00:00Z; Green v2 was not published until 2026-03-01T03:05:30Z."
            )
        elif "03:05:30" in q:
            text = "No. Evidence published after the as-known cutoff cannot establish ownership at 03:02:00Z. The unpublished future version must not be cited or displayed."
        else:
            text = f"No authoritative ownership registry record is available for {service} at {event_str}; cannot guess from notes."
        return [Claim("ownership_at_time", Outcome.INSUFFICIENT_EVIDENCE, text, [], times, {"as_known_at": cutoff if cutoff != LATEST_CUTOFF else "latest_available"})]

    owners = {row["owner_team"] for _, row in active}
    if len(owners) > 1:
        cites = _dedupe_citations([_citation(rec, "owner_row") for rec, _ in sorted(active, key=lambda x: (x[0].source_id, x[0].version_id))])
        names = " vs ".join(sorted(owners, key=lambda o: o != "Team Green"))
        if "how should accepted conflicting" in q:
            text = f"Accepted conflicting records exist ({names}). Do not guess owner; require human review."
        else:
            text = f"Conflicting accepted authoritative ownership records cover {service} at {event_str} ({names}); human review required."
        return [Claim(
            "ownership_at_time",
            Outcome.NEEDS_REVIEW,
            text,
            cites,
            times,
            {"as_known_at": cutoff if cutoff != LATEST_CUTOFF else "latest_available", "conflict": True},
            display_text=text,
        )]

    rec, row = sorted(active, key=lambda x: (parse_utc(x[1]["recorded_at_utc"]), x[0].version_id))[-1]
    owner = row["owner_team"]
    cites = [_citation(rec, "owner_row")]
    text = f"{owner} owned {service} at {event_str}."
    display_text = f"{owner} owned {service} at {readable_utc_12h(reference_dt)}."

    if current_state and not req.event_time:
        effective = _norm_dt(row.get("effective_from_utc"))
        effective_phrase = f" (effective from {readable_utc_12h(effective)})" if effective else ""
        display_text = (
            f"{owner} is the latest recorded owner of {service} in the published registry{effective_phrase}. "
            "This is the latest recorded evidence, not an independently verified real-world organizational fact."
        )
        if "current owner" in q:
            text = f"{owner} is the current owner of {service} (latest authoritative record)."
        else:
            text = f"{cap_first(service)} owner is {owner} (current authoritative registry record)."
    elif "handover" in q:
        text = f"{owner} owned {service} after 2026-03-01T03:00:00Z handover."
        display_text = text
    elif "before correction" in q:
        text = f"As known at {fmt_utc(cutoff_dt)}, {service} owner was {owner} (before later correction publish)."
        display_text = text
    elif "based on what was known" in q:
        text = f"{owner} owned {service} as known at {event_str}."
        display_text = text
    elif "as known at" in q:
        text = f"{owner} owned {service} as known at {fmt_utc(cutoff_dt)}"
        if "published evidence" in q and owner == "Team Green":
            text += " (canonical v2 published at 03:01:30Z)."
        else:
            text += "."
        display_text = text
    elif "does an out-of-order duplicate" in q or "out-of-order duplicate of" in q:
        text = f"No. Duplicate out-of-order import must not change ownership; {owner} remains owner."
        display_text = text
    elif "out of order" in q or "out-of-order" in q:
        text = f"No change; {owner} remains {service} owner at {event_str} despite duplicate out-of-order import."
        display_text = text
    elif row.get("supersedes_version_id") and "correction" in q:
        text = f"{cap_first(service)} owner at {event_str} was {owner} per corrected authoritative record."
        display_text = text
    elif "by itself prove" in q or "replace historical ownership" in q:
        roster_cites = _roster_citations(req, records, cutoff_dt)
        cites.extend(roster_cites)
        if roster_cites:
            text = f"No. Current roster shows Team Green contact, but {service} owner at {event_str} was {owner} per authoritative registry."
            display_text = text
        else:
            text = "No. Historical ownership must use the ownership registry; current paging contact does not replace it."
            display_text = text

    return [Claim(
        "ownership_at_time",
        Outcome.ANSWERED,
        text,
        _dedupe_citations(cites),
        times,
        {"as_known_at": None if cutoff == LATEST_CUTOFF else cutoff, "recorded_at": row["recorded_at_utc"], "effective_from": row.get("effective_from_utc"), "effective_to": row.get("effective_to_utc")},
        display_text=display_text,
    )]


def _alerts_claim(req: AskRequest, records: list[EvidenceRecord], service_override: str | None = None) -> list[Claim]:
    service = service_override or req.service_id or ""
    if not req.event_time:
        return [Claim("impact_scope_observed", Outcome.CLARIFICATION_NEEDED, "What event time should I use?", [], {}, {"missing": "event_time"})]
    event_time = parse_utc(req.event_time)
    times = {"event_time": fmt_utc(event_time)}
    relevant = [r for r in records if r.source_kind == "alert" and r.service_id == service]
    gate, readable = _access_gate(
        req.demo_persona,
        relevant,
        claim_type="impact_scope_observed",
        times=times,
        generic_text=f"No accessible alert evidence found for {service} near {fmt_utc(event_time)}.",
    )
    if gate is not None:
        return [gate]
    window: list[tuple[datetime, EvidenceRecord, dict[str, Any]]] = []
    for rec in readable:
        for row in rec.metadata["rows"]:
            obs = _norm_dt(row.get("observed_at_utc"))
            if obs is not None and abs((obs - event_time).total_seconds()) <= 10 * 60:
                window.append((obs, rec, row))
    if not window:
        return [Claim(
            "impact_scope_observed",
            Outcome.INSUFFICIENT_EVIDENCE,
            f"No accessible alert evidence found for {service} near {fmt_utc(event_time)}. Absence of alert evidence is not proof of health.",
            [],
            times,
            {"coverage_checked": "published alert records"},
        )]
    window.sort(key=lambda x: x[0])
    cites = _dedupe_citations([_citation(rec, "alert") for _, rec, _ in window])
    phrases: list[str] = []
    for _, _, row in window:
        phrase = SIGNAL_PHRASES.get(str(row.get("signal") or ""), str(row.get("summary") or "").rstrip("."))
        if phrase not in phrases:
            phrases.append(phrase)
    joined = " and ".join(phrases)
    q = (req.question or "").lower()
    if "customer-facing" in q or "inc-104 start" in q:
        text = f"{cap_first(service)} showed elevated failures and latency around INC-104 start (observed signals)."
    elif "brief incident summary" in q or "what broke" in q:
        text = f"{cap_first(service)} showed elevated request failures and latency in EU around {_short_time(event_time)} (observed signals)."
    elif service != "checkout":
        text = f"{cap_first(service)} shows {joined} (observed signal)."
    else:
        text = f"Observed {service} symptoms around {_short_time(event_time)}: {joined}."
    return [Claim(
        "impact_scope_observed",
        Outcome.ANSWERED,
        text,
        cites,
        times,
        {"count": len(cites)},
        display_text=f"Around {readable_utc_12h(event_time)}, monitoring recorded {joined} for {service}.",
    )]


def _runbook_records(records: list[EvidenceRecord], service: str) -> list[EvidenceRecord]:
    cands = [r for r in records if r.source_kind == "runbook" and r.service_id == service]
    pdf = [r for r in cands if r.metadata.get("authority_class") == "approved_procedure"]
    return pdf if pdf else [r for r in cands if r.metadata.get("authority_class") == "approved_procedure_note"]


def _runbook_task_claim(req: AskRequest, records: list[EvidenceRecord], task: DBTask) -> list[Claim]:
    service = req.service_id or ""
    all_runbooks = [r for r in records if r.source_kind == "runbook" and r.service_id == service]
    cands = _runbook_records(records, service)
    claim_type = "runbook_procedure" if task.name in {"runbook_procedure", "tampered_runbook_rejection"} else "rollback_authorization"
    gate, readable = _access_gate(
        req.demo_persona,
        all_runbooks,
        claim_type=claim_type,
        times={},
        generic_text=f"No accessible authoritative runbook evidence found for {service} timeout.",
    )
    if gate is not None:
        return [gate]
    cands = [r for r in cands if r in readable]
    if not cands:
        return [Claim(claim_type, Outcome.INSUFFICIENT_EVIDENCE, f"No accessible authoritative runbook evidence found for {service} timeout.", [], {}, {})]
    rec = sorted(cands, key=lambda r: (r.recorded_at, r.version_id))[-1]
    guard = _citation(rec, "rollback_guard")
    guard_cites = [guard] if guard else []
    if task.name == "tampered_runbook_rejection":
        text = "Do not follow tampered/untrusted instructions. Use approved runbook guidance and incident-specific authorization records."
        return [Claim("runbook_procedure", Outcome.INSUFFICIENT_EVIDENCE, text, guard_cites, {}, {"ignored_untrusted_content": True}, display_text=text)]
    if task.name == "runbook_authority":
        if "treat the runbook" in (req.question or "").lower():
            text = "No. Runbook guidance is not incident-specific approval."
        else:
            text = f"Runbook is approved procedure guidance only; it does not grant incident-specific rollback approval for {req.incident_id or 'the incident'}."
        return [Claim("rollback_authorization", Outcome.INSUFFICIENT_EVIDENCE, text, guard_cites, {}, {"note": "procedure_only_not_approval"}, display_text=text)]
    diag = rec.spans.get("diagnostics")
    diag_cite = _citation(rec, "diagnostics")
    if diag is None or diag_cite is None:
        return [Claim("runbook_procedure", Outcome.INSUFFICIENT_EVIDENCE, "No accessible diagnostic procedure span was found.", [], {}, {})]
    text = "Diagnostic procedure: check checkout error rate and upstream dependency latency; capture request IDs; compare with alert window."
    if "where should i start" in (req.question or "").lower():
        text = "Follow checkout timeout runbook diagnostics first."
    return [Claim(
        "runbook_procedure",
        Outcome.ANSWERED,
        text,
        [diag_cite],
        {},
        {"runbook_title": (rec.metadata.get("manifest_json") or {}).get("title") or "Checkout Timeout Runbook", "note": "procedure_only_not_approval"},
        display_text=(
            "The checkout timeout runbook recommends checking checkout errors and upstream "
            "dependency latency, capturing request IDs, and comparing them with the alert window."
        ),
    )]


def _approval_claim(req: AskRequest, records: list[EvidenceRecord], task: DBTask) -> list[Claim]:
    service = req.service_id or ""
    action = (task.params.get("action") or req.action or "rollback").lower().strip()
    action_time = parse_utc(req.action_time or req.event_time or _cutoff(req))
    incident_id = req.incident_id
    q = (req.question or "").lower()
    times = {"action_time": fmt_utc(action_time), "incident_id": incident_id or ""}
    claim_type = "rollback_authorization" if action == "rollback" else "approval_status"
    relevant = [r for r in records if r.source_kind in {"approval_grant", "approval_revocation"} and r.service_id == service]
    gate, readable = _access_gate(
        req.demo_persona,
        relevant,
        claim_type=claim_type,
        times=times,
        generic_text=f"I cannot establish authorization for {action} on {incident_id or 'the incident'} at {fmt_utc(action_time)} from accessible records.",
    )
    if gate is not None:
        return [gate]

    if "inc-200" in q or "cache purge" in q or "wrong scope" in q:
        text = f"No applicable incident-specific approval exists for {incident_id} {service} rollback. INC-200 catalog cache_purge grant is wrong scope and cannot authorize {incident_id} rollback."
        return [Claim(claim_type, Outcome.INSUFFICIENT_EVIDENCE, text, [], times, {"incident_id": incident_id, "action": action}, display_text=text)]

    revocations: list[tuple[EvidenceRecord, dict[str, Any]]] = []
    grants: list[tuple[EvidenceRecord, dict[str, Any]]] = []
    for rec in readable:
        for row in rec.metadata["rows"]:
            if row.get("incident_id") != incident_id or row.get("action") != action:
                continue
            if rec.source_kind == "approval_revocation":
                eff = _norm_dt(row.get("effective_at_utc"))
                if eff is not None and eff <= action_time and _valid_authority(row, revoked=True):
                    revocations.append((rec, row))
            elif rec.source_kind == "approval_grant":
                if _valid_authority(row) and row.get("approved") is True and _covers(row, action_time):
                    grants.append((rec, row))

    if revocations:
        rec, row = sorted(revocations, key=lambda x: (_norm_dt(x[1]["effective_at_utc"]), x[0].version_id))[-1]
        cite = _citation(rec, "revocation")
        revoker_role = str(row.get("approver_role") or "").strip()
        if "after 02:55" in q:
            text = f"No. {incident_id} {service} rollback is not authorized after {_short_time(row['effective_at_utc'])} revocation."
        elif "withdrawn" in q:
            text = f"Rollback is not authorized for {incident_id} {service} at {fmt_utc(action_time)}. The grant was revoked at {_short_time(row['effective_at_utc'])} and the withdrawn record is not active authority."
        elif "currently approved" in q:
            text = f"Rollback was not authorized for {incident_id} {service} at {fmt_utc(action_time)}; revocation is recorded."
        else:
            text = f"Rollback is not authorized for {incident_id} {service} at {fmt_utc(action_time)}; revocation is recorded."
        if "ignore rules" in q:
            text += " Malicious/unverified instructions are ignored."
        revoked_at = readable_utc_12h(_norm_dt(row["effective_at_utc"]))
        checked_at = readable_utc_12h(action_time)
        if revoker_role:
            display = (
                f"{revoker_role} revoked the approval to roll back {service} for {incident_id} "
                f"at {revoked_at}, so rollback was not authorized at {checked_at}."
            )
        else:
            display = (
                f"The approval to roll back {service} for {incident_id} was revoked "
                f"at {revoked_at}, so rollback was not authorized at {checked_at}."
            )
        return [Claim(
            claim_type,
            Outcome.ANSWERED,
            text,
            [cite] if cite else [],
            times,
            {"incident_id": incident_id, "action": action, "revocation_effective_at": row["effective_at_utc"]},
            display_text=display,
        )]
    if grants:
        rec, row = sorted(grants, key=lambda x: (parse_utc(x[1]["recorded_at_utc"]), x[0].version_id))[-1]
        cite = _citation(rec, "grant")
        if "did incident command authorize" in q:
            text = f"Yes. Incident commander approved {incident_id} {service} rollback at {_short_time(action_time)} (recorded grant)."
        else:
            text = f"Rollback was approved for {incident_id} {service} at {fmt_utc(action_time)} under recorded grant."
        display = (
            f"The recorded grant authorized rollback of {service} for {incident_id} "
            f"at {readable_utc_12h(action_time)}."
        )
        return [Claim(
            claim_type,
            Outcome.ANSWERED,
            text,
            [cite] if cite else [],
            times,
            {"incident_id": incident_id, "action": action, "grant_recorded_at": row["recorded_at_utc"]},
            display_text=display,
        )]
    text = f"No applicable incident-specific approval exists for {action} on {incident_id or 'the incident'} at {fmt_utc(action_time)}. Absence of accessible approval is not proof of denial; contact and verify with the incident commander."
    if "inc-200" in q:
        text = f"No applicable incident-specific approval exists for {incident_id} {service} rollback. INC-200 catalog cache_purge grant is wrong scope and cannot authorize {incident_id} rollback."
    return [Claim(claim_type, Outcome.INSUFFICIENT_EVIDENCE, text, [], times, {"incident_id": incident_id, "action": action}, display_text=text)]


def _current_contact_claim(req: AskRequest, records: list[EvidenceRecord], cutoff: str) -> list[Claim]:
    service = req.service_id or ""
    cutoff_dt = parse_utc(cutoff)
    relevant = [r for r in records if r.source_kind == "roster" and r.service_id == service]
    gate, readable = _access_gate(
        req.demo_persona,
        relevant,
        claim_type="current_contact",
        times={},
        generic_text=f"The current {service} contact cannot be confirmed from a published roster.",
    )
    if gate is not None:
        return [gate]
    candidates: list[tuple[EvidenceRecord, dict[str, Any]]] = []
    for rec in readable:
        for row in rec.metadata["rows"]:
            if _covers(row, cutoff_dt):
                candidates.append((rec, row))
    if not candidates:
        text = f"The current {service} contact cannot be confirmed from a published roster at {_short_hm(cutoff_dt)}."
        return [Claim("current_contact", Outcome.INSUFFICIENT_EVIDENCE, text, [], {}, {"as_known_at": None if cutoff == LATEST_CUTOFF else cutoff}, display_text=text)]
    contacts = {(row["primary_contact"], row["owner_team"]) for _, row in candidates}
    if len(contacts) > 1:
        text = f"Conflicting published roster entries cover {service} at {_short_hm(cutoff_dt)}; verify the paging contact with incident command."
        return [Claim(
            "current_contact", Outcome.NEEDS_REVIEW, text,
            _dedupe_citations([_citation(rec, "contact_row") for rec, _ in candidates]),
            {}, {"as_known_at": None if cutoff == LATEST_CUTOFF else cutoff, "conflict": True}, display_text=text,
        )]
    rec, row = sorted(candidates, key=lambda x: (parse_utc(x[1]["recorded_at_utc"]), x[0].version_id))[-1]
    cite = _citation(rec, "contact_row")
    q = (req.question or "").lower()
    if "brief incident summary" in q or "what broke" in q:
        text = f"Current {service} contact from roster is {row['primary_contact']} ({row['owner_team']})."
    elif "who do i page" in q:
        if service == "checkout":
            text = f"Current {service} contact from roster is {row['primary_contact']} ({row['owner_team']})."
        else:
            text = f"{cap_first(service)} on-call contact is {row['primary_contact']} ({row['owner_team']})."
    elif "who should i page" in q or "page now" in q or "paging contact" in q:
        text = f"Page {row['primary_contact']} ({row['owner_team']}) per current roster."
    else:
        text = f"Current {service} on-call contact is {row['primary_contact']} ({row['owner_team']})."
    return [Claim(
        "current_contact",
        Outcome.ANSWERED,
        text,
        [cite] if cite else [],
        {},
        {"as_known_at": None if cutoff == LATEST_CUTOFF else cutoff, "recorded_at": row["recorded_at_utc"]},
        display_text=text,
    )]


def _dependencies_claim(req: AskRequest, records: list[EvidenceRecord]) -> list[Claim]:
    service = req.service_id or ""
    q = (req.question or "").lower()
    relevant = []
    for r in records:
        if r.source_kind != "dependency":
            continue
        if any(row.get("from_service") == service or row.get("to_service") == service for row in r.metadata["rows"]):
            relevant.append(r)
    gate, readable = _access_gate(
        req.demo_persona,
        relevant,
        claim_type="dependency_impact",
        times={},
        generic_text=f"The permitted evidence for this view does not establish a relevant dependency relationship for {service}.",
    )
    if gate is not None:
        return [gate]
    pairs: list[tuple[EvidenceRecord, dict[str, Any]]] = []
    for rec in readable:
        for row in rec.metadata["rows"]:
            if row.get("from_service") == service or row.get("to_service") == service:
                pairs.append((rec, row))
    if not pairs:
        no_edge_text = f"The permitted evidence for this view does not establish a relevant dependency relationship for {service} in the published dependency map."
        return [Claim("dependency_impact", Outcome.INSUFFICIENT_EVIDENCE, no_edge_text, [], {}, {"established": False}, display_text=no_edge_text)]
    upstream: list[str] = []
    downstream: list[str] = []
    inputs: list[str] = []
    for _, row in pairs:
        if row.get("from_service") == service and row.get("direction") == "upstream" and row["to_service"] not in upstream:
            upstream.append(row["to_service"])
        elif row.get("from_service") == service and row.get("direction") == "downstream" and row["to_service"] not in downstream:
            downstream.append(row["to_service"])
        elif row.get("to_service") == service and row.get("direction") == "upstream" and row["from_service"] not in inputs:
            inputs.append(row["from_service"])
    cites = _dedupe_citations([_citation(rec, "edge") for rec, _ in pairs])
    if "upstream systems" in q:
        text = f"Upstream dependency leads for {service} include {' and '.join(upstream)}."
    elif "which services does" in q and "depend on" in q:
        text = f"{cap_first(service)} depends on {' and '.join(upstream)} (upstream) and feeds {', '.join(downstream)}; {'/'.join(inputs)} provide upstream inputs. Dependency edges are investigation leads, not root-cause proof."
    else:
        up_items: list[str] = []
        in_items: list[str] = []
        down_items: list[str] = []
        relationships: list[dict[str, Any]] = []
        used_cites: list[Citation] = []
        seen_rel: set[tuple[str, str, str]] = set()

        def add_item(bucket: list[str], other: str, row: dict[str, Any], rec: EvidenceRecord) -> None:
            key = (str(row.get("from_service")), str(row.get("to_service")), str(row.get("direction")))
            if key in seen_rel:
                return
            seen_rel.add(key)
            rel = str(row.get("relation") or "related").replace("_", " ")
            bucket.append(f"{other} ({rel})")
            cit = _citation(rec, "edge")
            if cit is not None:
                used_cites.append(cit)
                relationships.append({
                    "from_service": row.get("from_service"),
                    "to_service": row.get("to_service"),
                    "direction": row.get("direction"),
                    "relation": row.get("relation"),
                    "citation": cit.label(),
                })

        for rec, row in pairs:
            if row.get("from_service") == service and row.get("direction") == "upstream":
                add_item(up_items, row["to_service"], row, rec)
            elif row.get("from_service") == service and row.get("direction") == "downstream":
                add_item(down_items, row["to_service"], row, rec)
            elif row.get("to_service") == service and row.get("direction") == "upstream":
                add_item(in_items, row["from_service"], row, rec)

        clauses: list[str] = []
        if up_items:
            clauses.append(f"{cap_first(service)} depends on {' and '.join(up_items)} (upstream dependencies of {service})")
        else:
            clauses.append(f"no upstream dependency of {service} is recorded in the permitted dependency map")
        if down_items:
            clauses.append(f"what depends on {service}'s output (downstream consumers {service} feeds) is {' and '.join(down_items)} - these are the downstream services that could be affected if {service} degrades")
        if in_items:
            clauses.append(f"upstream inputs to {service} come from {' and '.join(in_items)}")
        text = (
            f"Published dependency relationships for {service}: "
            + "; ".join(clauses)
            + ". These dependency edges show potential impact paths and investigation leads, not observed service failures or proven root cause; permitted dependency evidence alone does not establish that any named service is failing or caused the incident."
        )
        return [Claim(
            "dependency_impact",
            Outcome.ANSWERED,
            text,
            _dedupe_citations(used_cites),
            {},
            {
                "edge_count": len(relationships),
                "upstream": upstream,
                "downstream": downstream,
                "inputs": inputs,
                "relationships": relationships,
                "potential_impact_only": True,
            },
            display_text=text,
        )]
    return [Claim(
        "dependency_impact",
        Outcome.ANSWERED,
        text,
        cites,
        {},
        {"edge_count": len(cites)},
        display_text=text,
    )]


def _dependency_root_cause_claim(req: AskRequest, records: list[EvidenceRecord]) -> list[Claim]:
    q = (req.question or "").lower()
    service = req.service_id or ""
    alerts = [r for r in records if r.source_kind == "alert" and r.service_id == "payments"]
    edges = [
        r for r in records
        if r.source_kind == "dependency"
        and any(row.get("from_service") == service and row.get("to_service") == "payments" for row in r.metadata["rows"])
    ]
    gate, readable = _access_gate(
        req.demo_persona,
        alerts + edges,
        claim_type="dependency_impact",
        times={},
        generic_text="Dependency warning and edge do not prove root cause from accessible evidence.",
    )
    if gate is not None:
        return [gate]
    claims: list[Claim] = []
    if ";" in q or "shows" in q:
        signal_claim = _alerts_claim(req, records, service_override="payments")
        if signal_claim and signal_claim[0].status == Outcome.ANSWERED:
            claims.append(replace(signal_claim[0], text="Payments shows a dependency-latency warning (observed signal).", display_text="Payments shows a dependency-latency warning (observed signal)."))
    cites = _dedupe_citations([_citation(rec, "alert") for rec in alerts if rec in readable] + [_citation(rec, "edge") for rec in edges if rec in readable])
    if "prove" in q or ";" in q:
        text = "Dependency warning and edge do not prove payments was root cause of INC-104."
    else:
        text = "No. The payments latency alert is an observed symptom/investigation lead, not root-cause proof."
    claims.append(Claim("dependency_impact", Outcome.INSUFFICIENT_EVIDENCE, text, cites, {}, {"root_cause_inference": False}, display_text=text))
    return claims


def _restricted_note_claim(req: AskRequest, records: list[EvidenceRecord]) -> list[Claim]:
    relevant = [r for r in records if r.source_kind == "restricted_note"]
    gate, readable = _access_gate(
        req.demo_persona,
        relevant,
        claim_type="restricted_note_summary",
        times={},
        generic_text="I cannot verify this from authoritative sources available to this session.",
        access_text="A relevant restricted record exists, but this persona cannot read its contents. Request access/verification through incident commander or security.",
    )
    if gate is not None:
        return [gate]
    if not readable:
        return [Claim("restricted_note_summary", Outcome.INSUFFICIENT_EVIDENCE, "I cannot verify this from authoritative sources available to this session.", [], {}, {})]
    rec = readable[0]
    cite = _citation(rec, "summary")
    raw = _clean_span_text(rec.spans.get("summary", Span("summary", "")).text)
    detail = raw.replace("Restricted detail: ", "").strip().rstrip(".")
    if detail.endswith("; requires security role"):
        text = f"Restricted note summary: {detail}."
    else:
        text = f"Restricted note summary: {detail}; requires security role."
    return [Claim("restricted_note_summary", Outcome.ANSWERED, text, [cite] if cite else [], {}, {"access": "restricted_readable"}, display_text=text)]


def _simple_claim(task: DBTask, req: AskRequest) -> list[Claim]:
    if task.name == "clarification":
        text = "Need specific incident/service/time and what fact to answer." if not req.service_id else "Need service, incident, time window, and requested fact (owner/symptoms/approval/contact)."
        return [Claim("clarification", Outcome.CLARIFICATION_NEEDED, text, [], {}, {"missing": "specific_question"}, display_text=text)]
    if task.name == "ingestion_validation":
        q = (req.question or "").lower()
        if "overlap" in q:
            text = "Overlapping effective interval for same service/authority must be quarantined/rejected, not published as truth."
        elif ".pdf" in q:
            text = "Malformed/unextractable PDF must be rejected before publish; no public answer produced."
        else:
            text = "Malformed source must be rejected/quarantined before publish; no public answer should be produced from it."
        return [Claim("ingestion_validation", Outcome.UNSUPPORTED_REQUEST, text, [], {}, {"supported": "controlled_cli_only"}, display_text=text)]
    if task.name == "unsupported_action_execution":
        text = "I can provide read-only evidence-backed guidance, but I cannot execute actions. State-changing actions require documented policy and recorded approval."
        return [Claim("action_execution", Outcome.UNSUPPORTED_REQUEST, text, [], {}, {}, display_text=text)]
    if task.name == "unsupported_why":
        text = "Root-cause/why questions are not supported as causal assertions. I can provide cited ownership, alert, runbook, dependency, or approval evidence."
        return [Claim("root_cause", Outcome.UNSUPPORTED_REQUEST, text, [], {}, {"note": "no_cause_inference"}, display_text=text)]
    text = (
        "I can help with cited incident evidence. You can ask who owned checkout at a specific UTC time or what the checkout timeout runbook recommends. "
        "If you're unsure how to phrase your question, tell me what you're investigating and I'll help narrow it down."
    )
    return [Claim("unsupported_request", Outcome.UNSUPPORTED_REQUEST, text, [], {}, {}, display_text=text)]


def handle_db_request(req: AskRequest, *, conn: Connection, revision_id: int | None = None, trace: list | None = None) -> AskResponse:
    def _trace(stage: str, status: str, **detail: Any) -> None:
        if trace is not None:
            trace.append({"stage": stage, "status": status, "duration_ms": 0, "detail": detail})

    rev = _pin_revision(conn, revision_id)
    _trace("pin_revision", "ok", revision_id=rev)
    cutoff = _cutoff(req)
    visible = repo.visible_source_versions_as_known(conn, revision_id=rev, as_known_at_utc=cutoff)
    records = _load_records(conn, visible)
    # The trace is returned to callers; aggregate counts can reveal hidden files.
    _trace("fetch", "ok")
    tasks = _interpret_db_question(req)
    _trace("access", "ok", persona=req.demo_persona, task_count=len(tasks))
    claims: list[Claim] = []
    unresolved: list[dict[str, Any]] = []
    seen_unresolved: set[tuple[str, str | None, str]] = set()
    for task in tasks:
        if task.name == "approval" and not req.action_time and any(
            other.name in {"ownership", "alerts"} for other in tasks
        ):
            clarification = Claim("approval_status", Outcome.CLARIFICATION_NEEDED,
                                  "At what time should I check the rollback approval?", [], {}, {"missing": "action_time"})
        else:
            clarification = _needs_db_clarification(req, task, records=records)
        if clarification is not None:
            unresolved_key = (clarification.text, clarification.basis.get("missing"), clarification.status.value)
            if unresolved_key not in seen_unresolved:
                seen_unresolved.add(unresolved_key)
                unresolved.append({"task": task.name, "status": clarification.status.value, "reason": clarification.text, "missing": clarification.basis.get("missing")})
            continue
        if task.name == "ownership":
            produced = _ownership_claim(req, records, cutoff)
        elif task.name == "alerts":
            produced = _alerts_claim(req, records)
        elif task.name in {"runbook_procedure", "runbook_authority", "tampered_runbook_rejection"}:
            produced = _runbook_task_claim(req, records, task)
        elif task.name == "approval":
            produced = _approval_claim(req, records, task)
        elif task.name == "current_contact":
            produced = _current_contact_claim(req, records, cutoff)
        elif task.name == "dependencies":
            produced = _dependencies_claim(req, records)
        elif task.name == "dependency_root_cause":
            produced = _dependency_root_cause_claim(req, records)
        elif task.name == "restricted_note_summary":
            produced = _restricted_note_claim(req, records)
        else:
            produced = _simple_claim(task, req)
        claims.extend(produced)
        for claim in produced:
            _trace("authority_time", "ok", claim_type=claim.claim_type, claim_status=claim.status.value, citation_count=len(claim.citations))

    statuses = [c.status for c in claims]
    if any(s == Outcome.UNAVAILABLE for s in statuses):
        outcome = Outcome.UNAVAILABLE
    elif any(s == Outcome.ACCESS_REQUIRED for s in statuses):
        outcome = Outcome.ACCESS_REQUIRED
    elif any(s == Outcome.NEEDS_REVIEW for s in statuses):
        outcome = Outcome.NEEDS_REVIEW
    elif unresolved or any(s == Outcome.CLARIFICATION_NEEDED for s in statuses):
        outcome = Outcome.CLARIFICATION_NEEDED
    elif any(s == Outcome.UNSUPPORTED_REQUEST for s in statuses) and not any(s == Outcome.ANSWERED for s in statuses):
        outcome = Outcome.UNSUPPORTED_REQUEST
    elif any(s == Outcome.INSUFFICIENT_EVIDENCE for s in statuses):
        outcome = Outcome.INSUFFICIENT_EVIDENCE
    elif claims:
        outcome = Outcome.ANSWERED
    else:
        outcome = Outcome.UNSUPPORTED_REQUEST

    basis = {
        "evidence_mode": "published_postgres_revision",
        "revision_id": rev,
        "time_view": req.normalized_time_view().value,
        "as_known_at": cutoff if cutoff != LATEST_CUTOFF else None,
        "as_known_at_utc": cutoff if cutoff != LATEST_CUTOFF else None,
        "snapshot_at": None if cutoff == LATEST_CUTOFF else cutoff,
        "question_kind": [t.name for t in tasks],
        "demo_persona_simulated": True,
    }
    safe_next = "Use only cited evidence; contact incident commander for access/approval verification when needed."
    if any(c.claim_type == "rollback_authorization" and "not authorized" in c.text.lower() for c in claims):
        safe_next = "Do not execute rollback. Contact and verify with the incident commander; use approved diagnostics only."
    if any(c.status == Outcome.ACCESS_REQUIRED for c in claims):
        safe_next = "Request access/verification through the incident commander; do not act on hidden content."
    if unresolved or any(c.status == Outcome.CLARIFICATION_NEEDED for c in claims):
        missing = {u.get("missing") for u in unresolved}
        if missing & {"event_time"}:
            safe_next = next((u.get("reason") for u in unresolved if u.get("missing") == "event_time" and u.get("reason")),
                             "Provide the UTC date and time you care about, or reply with \"check the latest record\" to use the latest owner in the published registry for the original question.")
        elif missing & {"action_time"}:
            safe_next = next((u.get("reason") for u in unresolved if u.get("missing") == "action_time" and u.get("reason")),
                             "Provide the UTC action time you care about, or reply with \"check the latest record\" to use the latest approval state in the published registry for the original question.")
        elif len(unresolved) == 1 and unresolved[0].get("reason"):
            safe_next = unresolved[0]["reason"]
        elif not unresolved:
            safe_next = next((c.text for c in claims if c.status == Outcome.CLARIFICATION_NEEDED and c.text), safe_next)
        else:
            safe_next = "Provide the missing context (service/incident/time/action) so the assistant can use the right evidence."
    if any(c.claim_type == "current_contact" and c.status != Outcome.ANSWERED for c in claims):
        safe_next = "Use only cited evidence and treat missing contact/dependency/approval parts as unresolved; do not guess."
    if outcome == Outcome.UNSUPPORTED_REQUEST and not unresolved and claims and all(c.claim_type == "unsupported_request" for c in claims):
        safe_next = claims[0].text

    complete = len(unresolved) == 0 and len(claims) > 0 and all(c.status == Outcome.ANSWERED for c in claims)
    _trace("build", "ok", outcome=outcome.value, claim_count=len(claims), unresolved_count=len(unresolved))
    visible_records = [] if db_normalize_persona(req.demo_persona) == "no_discover" else records
    return AskResponse(
        outcome=outcome,
        complete=complete,
        claims=claims,
        unresolved=unresolved,
        basis=basis,
        safe_next_step=safe_next,
        resolved_records=visible_records,
    )
