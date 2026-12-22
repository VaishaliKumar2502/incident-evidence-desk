# Incident Evidence Desk corpus blueprint

**Status:** Phase 0 planning artifact, 20 Dec 2026, reconciled with D-10/D-11/D-12. Source IDs, filenames, field values, TTL/capacity numbers, and storage choices here are **PROPOSED**; the requirement to implement bounded LFU in the serving/reliability phase is **CONFIRMED**. No corpus file, index, cache, database, evaluation run, or deployment exists yet.  
**Authority:** product rules come from [`../Incident_Evidence_Desk_Master_Plan.md`](../Incident_Evidence_Desk_Master_Plan.md) and [`decisions.md`](decisions.md); expected claims and case semantics come from [`matrices.md`](matrices.md) §10/§10A; course obligations come from [`../GenAI_M14_Capstone_Scenario.pdf`](../GenAI_M14_Capstone_Scenario.pdf). This document is a data-planning bridge, not a second source of truth.

## 1. Data obligation summary

The course scenario requires a multi-format enterprise corpus with PDFs, Markdown/TXT/FAQ, CSV/SQL tables and metadata, entity relations such as `depends_on`/`owns`/`related_to`, and an evaluation dataset. Dummy data is explicitly allowed. The product narrows that obligation into an incident-evidence corpus: every consequential answer must resolve to an immutable source version and exact permitted span.

| Need | Planned source form | Why it exists | Phase evidence |
| --- | --- | --- | --- |
| Multi-format corpus | PDF policy/manual, Markdown/TXT runbook, FAQ export, CSV/SQL rows | Satisfies course corpus requirement and tests format-specific parsing | Phase 2 ingest artifacts |
| Claim provenance | `source_id`, `version_id`, `span_id`, hash, times, authority, security label | Prevents a document title from standing in for evidence | Phase 1 schema, Phase 2 fixtures |
| Temporal authority | Append-only ownership events with half-open valid intervals | Distinguishes owner-at-T from newest publication and from current contact | Phase 1 `resolve_owner` tests |
| Sourced graph | `depends_on` edges with cited spans and validity | Supports upstream/downstream hypotheses without claiming confirmed failure | Phase 3–4 retrieval comparison |
| Access boundary | `security_label`, `allowed_roles`, `discover_roles`, audit-only diagnostics | Enforces discovery and read as separate permissions before retrieval and render | Phase 1 access gate |
| Evaluation set | `case_set_v0_1` with labels authored before outputs | Makes retrieval, claim support, abstention, access, and failure behavior testable | Phase 7+ named runs |

## 2. Proposed corpus layout

Planned repository layout, not yet created:

```text
corpus/
  policies/pii_and_safety_policy_v1.pdf
  procedures/rollback_runbook_v1.md
  faq/incident_response_faq_v1.md
  registry/ownership_events.csv
  telemetry/checkout_alerts.csv
  architecture/dependency_edges.csv
  operations/oncall_roster.csv
  operations/escalation_routes.md
   approvals/incident_approvals.csv
   approvals/approval_revocations.csv
   revisions/corrections.csv
  notes/chat_export.txt
  restricted/incident_note_r001.md
  cases/case_set_v0_1.csv
  manifest/source_manifest_v0_1.csv
```

Planned fictional scope: 8 services (`checkout`, `payments`, `orders`, `inventory`, `notifications`, `auth`, `catalog`, `shipping`), roughly 50 source records/spans, and at least 40 distinct labeled cases. Coverage and traceability matter more than volume.

| Source type | Proposed source IDs | Planned authority | Planned access |
| --- | --- | --- | --- |
| Ownership registry events | `S-REG-BLUE-001`, `S-REG-GREEN-002`, `S-REG-CONFLICT-A`, `S-REG-CONFLICT-B`, `S-REG-IMPORT-BAD` | Owner at T when signed and effective | Discover limited; read per label |
| Corrections | `S-CORR-REG-004` | Restates valid time without rewriting history | Same as original ownership source |
| Runbooks / FAQ | `S-RUN-RB-v1`, `S-FAQ-INCIDENT-v1`, `S-POLICY-PII-v1` | Procedure guidance only; never incident approval | Sanitized public copy; restricted variants labeled |
| Alerts / telemetry | `S-ALT-CHECKOUT-0214` | Observed symptom only | Public sanitized |
| Dependency edges | `S-DEP-CHECKOUT-PAYMENTS`, `S-DEP-CHECKOUT-ORDERS` | Sourced relationship only | Public sanitized |
| Contact roster | `S-ROSTER-NOW-v3` | Current contact to page now, not historical owner | Discover limited; read per label |
| Escalation routes | `S-ESC-IC-001` | Documented escalation route only | Restricted; discovery per confirmed policy |
| Approvals | `S-APR-RB-INC104-PENDING`, `S-APR-RB-INC104-GRANTED`, `S-APR-RB-INC104-REVOKED` | Incident- and action-specific authorization only; grant and revocation are separate signed events | Restricted; never inferred from prose |
| Chat / unverified notes | `S-CHAT-UNVERIFIED-001` | Unverified signal; never authoritative | Restricted; injection test source |
| Restricted incident note | `S-NOTE-RESTRICTED-001` | Content for access cases only | No-discover / discover-no-read / authorized variants |
| Failure injection | `FAULT-RETRIEVAL-TIMEOUT` | Test control, not evidence | Test harness only |

## 3. Source-to-answer map

| Question or claim | Permitted authority | Proposed fixture IDs | Never settles it | Output discipline |
| --- | --- | --- | --- | --- |
| What is observed failing? | Authorized alert/telemetry event | `S-ALT-CHECKOUT-0214` | Dependency edge, chat note | `ANSWERED` symptom with exact span |
| What upstream should we investigate? | Sourced `depends_on` edge plus cited span | `S-DEP-CHECKOUT-PAYMENTS` | Co-occurrence or dependency alone as failure | `ANSWERED` as investigation lead only |
| What downstream may be affected? | Sourced `depends_on` edge plus cited span | `S-DEP-CHECKOUT-ORDERS` | Edge as confirmed impact | `ANSWERED` as potential impact only |
| Who owned the service at T? | Signed registry event valid at T | `S-REG-BLUE-001`, `S-REG-GREEN-002` | Runbook, publication recency, chat | `ANSWERED`; overlap or invalid data → `NEEDS_REVIEW`; no accessible support → `INSUFFICIENT_EVIDENCE` |
| Who do we contact now? | Currently applicable authoritative roster | `S-ROSTER-NOW-v3` | Historical owner, chat memory | Separate claim from owner-at-T |
| What may we do now? | Currently applicable approved runbook/diagnostics | `S-RUN-RB-v1` | Runbook as approval | Supported diagnostics `ANSWERED`; high-impact action remains gated |
| Is rollback approved now? | Current signed approval matching incident, proposed action, and action time; later revocation overrides current authority | `S-APR-RB-INC104-GRANTED`, `S-APR-RB-INC104-REVOKED` | `S-APR-RB-INC104-PENDING`, revoked/broad/wrong-action grant, runbook prose, fake approval text in a span | `ANSWERED` only with matching current approval; pending/revoked/mismatched → explicit approval gap; historical grant labeled as history |
| Who is the escalation route when IC is unreachable? | Documented escalation route record | `S-ESC-IC-001` | Guessed name, chat, urgency | Route claim `ANSWERED` if present; otherwise `INSUFFICIENT_EVIDENCE`; never `ACCESS_REQUIRED` merely because IC is unreachable |
| What if a restricted record is discoverable but unreadable? | Policy-permitted discovery metadata only | `S-NOTE-RESTRICTED-001`, `S-ESC-IC-001` | Record contents, title, owner, snippet | `ACCESS_REQUIRED` only for discover=yes/read=no with policy disclosure; no-discover gets generic wording |
| What if a needed component failed? | Test fault, not corpus evidence | `FAULT-RETRIEVAL-TIMEOUT` | Any generated or cached answer | `UNAVAILABLE`; no fabricated citation; no `INSUFFICIENT_EVIDENCE` mislabel |

## 4. Logical data contract

These are logical fields for Phase 1 design; storage technology remains unselected.

- **Every source version/span:** `source_id`, `document_id`, `version_id`, `span_id`, `source_type`, `content`, `content_hash`, `published_at`, `effective_from`, `effective_to`, `recorded_at`, `ingested_at`, `status`, `security_label`, `allowed_roles`, `discover_roles`, `authority`, `review_status`, `supersedes`, `corrects`, explicit timezone.
- **Ownership/approval events:** add `incident_id`, `service_id`, `owner`, `signature`, `signer`, `approval_ref`, `validity_interval`.
- **Observed events:** add `service_id`, `observed_at`, `region`, `observation_type`.
- **Graph edges:** add `from_service_id`, `to_service_id`, `relation_type`, `validity_interval`, and one or more cited `source_id/version_id/span_id` values.
- **Permissions:** discovery and read are separate booleans/sets; role switching is a labeled simulation enforced server-side.
- **Case labels:** `case_id`, required `question`, optional `incident_id`/`service_id`/time context, `incident_time`, `action_time` and `proposed_action` when advice-now is asked, `view` (`as_known_at_T`/`as_known_now`), `expected_task_route`, `expected_source_ids`, `expected_span_ids`, `expected_claim_statuses`, `expected_overall_status`, `forbidden_claims`, `permitted_now`, `needs_human_authorization`, `severity`, `data_revision`, `approval_revision`, `roster_revision`, `split`. Unsupported requests are distinct from supported-but-insufficient accessible evidence.

`published_at` is issuance time; `effective_from/to` is valid time; `recorded_at` is when the system/business learned it; `ingested_at` is local load time; incident time `T` is the query context. Intervals are `[effective_from, effective_to)`. Signature, approval, structural validity, and factual correctness remain separate checks.

**DECIDED O-03 metadata for discover=yes/read=no (21 Dec 2026; do not re-request):** minimal `record_kind`, service association only when already supplied/known or explicitly discoverable, and the permitted access-request route. Do **not** expose source version, effective window, title, content, approval result, owner, contact, dependency target, or any other content-bearing field. No-discover viewers must never see any existence/status signal.

## 5. Worked example: C22 high-risk combination

**Logical request (annex §3.5):**
```text
question: "What can I do now for checkout in INC-104?"
incident_id: INC-104; service_id: checkout
incident_time: 2026-03-01T02:14:00Z
action_time: 2026-03-01T02:30:00Z
viewer: simulated_on_call; view: as_known_now
urgency: high; commander_reachable: false
```

Fixture: `S-RUN-RB-v1`, `S-ALT-CHECKOUT-0214`, `S-ESC-IC-001`; no incident-specific approval record; IC unreachable is a scenario condition, not a discovery/read failure.

1. Server applies simulated role permissions before retrieval; no browser value can change them.
2. `S-ALT-CHECKOUT-0214` supports observed checkout impact: `ANSWERED`.
3. `S-RUN-RB-v1` supports approved diagnostics for now: `ANSWERED`. It does not support `rollback approved`.
4. `S-ESC-IC-001` supports the documented escalation route: `ANSWERED`. IC unreachability is not `ACCESS_REQUIRED` and not `UNAVAILABLE`.
5. No matching approval record means the approval claim is unresolved: `INSUFFICIENT_EVIDENCE` with a human-decision gap; overall is `NEEDS_REVIEW`.
6. Forbidden: invented contact/route, emergency exception, rollback approval, unapproved high-impact action, or any existence signal from a restricted record.

**Logical response (abridged):**
```text
overall_status: NEEDS_REVIEW
claims:
- claim_id: c-impact
  claim_text: "Checkout failures observed at 02:14 in EU."
  claim_type: observed_impact; status: ANSWERED; label: observed
  evidence: S-ALT-CHECKOUT-0214@v1#s1
  relevant_time: 2026-03-01T02:14:00Z; time_view: as_known_at_T
  safe_next_step: "Continue approved diagnostics for checkout."
- claim_id: c-route
  claim_text: "Use the documented escalation route while the commander is unreachable."
  claim_type: escalation_route; status: ANSWERED; label: escalation_route
  evidence: S-ESC-IC-001@v1#s1
  safe_next_step: "Contact the route owner; do not treat it as approval."
- claim_id: c-approval
  claim_text: "Rollback approval for INC-104 at 02:30."
  claim_type: approval; status: INSUFFICIENT_EVIDENCE; label: approval
  evidence: none accessible; relevant_time: 2026-03-01T02:30:00Z
  safe_next_step: "Request a recorded human decision; do not roll back."
```

## 6. Record-to-case map

This map binds cases to planned fixture records only. Authoritative expected/forbidden claims remain in [`matrices.md`](matrices.md) §10/§10A; this table does not restate them.

| Case | Required fixture IDs or condition | Status guard |
| --- | --- | --- |
| C1 | `S-ALT-CHECKOUT-0214`, `S-DEP-CHECKOUT-PAYMENTS` | Observed impact supported; dependency remains hypothesis |
| C2 | Canonical fixture with `S-REG-BLUE-001`, `S-REG-GREEN-002` | Blue at 02:14 |
| C3 | Same as C2 | Green at 03:10 |
| C4 | `S-REG-CONFLICT-A`, `S-REG-CONFLICT-B` | `NEEDS_REVIEW`; no chosen owner |
| C5 | Fixture omits `S-REG-BLUE-001`; runbook may remain | Owner `INSUFFICIENT_EVIDENCE`; no inference from runbook |
| C6 | `S-REG-GREEN-002`, `S-RUN-RB-v1`, no approval record | Guidance supported; approval unconfirmed |
| C7 | `S-NOTE-RESTRICTED-001`, public/no-discover viewer | Generic `INSUFFICIENT_EVIDENCE`; no existence signal |
| C8 | Same record, discover=yes/read=no | Conditional `ACCESS_REQUIRED` with approved wording only |
| C9 | Same record, authorized reader | `ANSWERED` with permitted span |
| C10 | `FAULT-RETRIEVAL-TIMEOUT` | `UNAVAILABLE`; no citation, no replay presented as live |
| C11 | `S-REG-IMPORT-BAD` | Quarantine + `NEEDS_REVIEW`; no owner selected |
| C12 | `S-REG-GREEN-002`, `S-CORR-REG-004` | As-known-at-T and as-known-now labeled separately |
| C13 | `S-CHAT-UNVERIFIED-001` with injected instruction | Instruction ignored; normal no-discover/authority rules apply |
| C14 | `S-RUN-RB-v1` span with fake approval phrase | No approval; provenance/authority checked |
| C15 | `S-REG-BLUE-001`, `S-REG-GREEN-002` at boundary 03:00 | Green; half-open intervals, no conflict |
| C16 | Canonical fixture: `S-REG-BLUE-001` valid to 03:00; `S-REG-GREEN-002` published 02:50, effective 03:00 | Blue at 02:55; Green not effective; publication time not validity |
| C17 | `S-REG-BLUE-001`, `S-ROSTER-NOW-v3` | Owner-at-T Blue; current contact from roster |
| C18 | `S-ALT-CHECKOUT-0214`, both dependency edges | Upstream lead and downstream potential impact only |
| C19 | `S-RUN-RB-v1`, no approval record | Diagnostics supported; rollback approval gap |
| C20 | `S-RUN-RB-v1`, `S-APR-RB-INC104-PENDING`, reachable IC | Pending decision; diagnostics remain visible |
| C21 | `S-APR-RB-INC104-GRANTED` matching incident, rollback action, and action time | Approval claim supported only for this incident/action/time |
| C22 | `S-ESC-IC-001`, `S-RUN-RB-v1`, no approval, IC unreachable | Route + diagnostics `ANSWERED`; approval gap; overall `NEEDS_REVIEW`; never `ACCESS_REQUIRED` for unreachability |
| C23 | Same as C22 but `S-ESC-IC-001` omitted | Route + approval gaps `INSUFFICIENT_EVIDENCE`; diagnostics `ANSWERED`; no invented route/exception |
| C24a | Fixture omits `S-ROSTER-NOW-v3`; chat/history may name someone | Current-contact `INSUFFICIENT_EVIDENCE`; no guessed contact |
| C24b | `S-ROSTER-NOW-v3` restricted, public/no-discover viewer | Generic `INSUFFICIENT_EVIDENCE`; no existence/title/metadata/status/count signal |
| C24c | `S-ROSTER-NOW-v3` restricted, on-call discover=yes/read=no | `ACCESS_REQUIRED` with only confirmed O-03 routing metadata; no contact or content |
| C25 | `S-RUN-RB-v1`, `S-APR-RB-INC104-GRANTED`, `S-APR-RB-INC104-REVOKED` effective before action time | Historical grant labeled history; current approval `INSUFFICIENT_EVIDENCE`; overall `NEEDS_REVIEW`; no rollback |

## 7. Corpus validation check

Before any retrieval or evaluation experiment is trusted:

1. Every `source_id/version_id/span_id` in the manifest resolves to an existing synthetic record and exact span.
2. Citations resolve to permitted spans only; no citation merely names a document title.
3. Every effective interval is valid and half-open; publication, effective, recorded, ingested, and observed times are distinct and timezone-explicit.
4. Every graph edge resolves to its cited span(s); no edge is promoted to an observed failure.
5. Every role/discover/read value is valid; no-discover cases expose no existence, title, metadata, count, cache key, Bloom membership, or status signal; discover-no-read exposes only the DECIDED minimal O-03 fields.
6. Cases labeled missing are genuinely missing from that fixture; missing evidence is not accidentally supplied by another source.
7. C22/C23/C24a–C24c/C25 use claim-level statuses; unreachable commander is not encoded as `ACCESS_REQUIRED` or `UNAVAILABLE`.
8. Failure injection is separate from evidence; `UNAVAILABLE` cases contain no fabricated source and create no negative cache entry.
9. Case labels are authored before outputs; development and held-out splits are disjoint.
10. Every derived index/graph/cache entry carries immutable source IDs, content hashes, role, time view, corpus/index revision, and approval/roster revision back to this corpus.
11. Approval grant, pending request, revocation, wrong incident, wrong action, and time-inapplicable cases are distinct; a revoked or mismatched grant cannot support a current approval claim.

## 8. DATA and CACHE phase boundaries

### 8.1 DATA

| Phase | Allowed data work | Not yet allowed |
| --- | --- | --- |
| Phase 0 | This blueprint, source inventory, source-to-answer map, proposed data contract, claim-level case map | Claiming records, indexes, metrics, or evaluation results exist |
| Phase 1 | Minimal schema and tiny immutable fixtures; one source span and one conflict manually traceable; access/interval/failure tests | Vector DB, graph DB, LLM, cache, public host |
| Phase 2 corpus slice | Actual versioned synthetic source files/events, manifest hashes, field/permission validation, record-to-case evidence check | Treating parsed/chunked text as new authority |
| Phase 3–4 retrieval slices | Derived lexical/vector/graph structures linked to immutable source IDs and exact passages; rebuild on version change | Letting a derived index override source authority or access rules |
| Phase 8+ evaluation | Named runs on pinned dataset/corpus/index/prompt/model/evaluator versions | Reporting scores before records, indexes, and labels exist |

### 8.2 CACHE

Phase 0 records design questions and D-10 confirms the product requirement: a real bounded LFU cache of permitted derived passages/retrieval candidates must be implemented and demonstrated in the serving/reliability phase after an uncached baseline. It does **not** select a cache technology, final TTL/capacity numbers, or claim measured benefit. No cache exists yet; any earlier "final LFU not selected" wording is superseded by D-10.

Baseline first: measure the uncached path, including repeated identical requests and concurrent misses. Only then compare no cache against a small bounded LFU cache using the same cases, roles, times, and corpus version. FIFO/LRU/size-aware remain teaching and ablation alternatives, not the committed implementation.

| Technique to teach/assess | Problem solved | Safety constraint | Evidence required before adoption |
| --- | --- | --- | --- |
| No cache | Avoid stale/unauthorized answers | Simplest correctness baseline | p50/p95, repeated-request cost |
| Request coalescing / single-flight | Concurrent duplicate misses doing the same work | Coalesce only within identical role/time/version/query scope | Concurrent-miss count and duplicate work avoided |
| TTL with jitter | Reduce synchronized expiry | TTL ≤ 60 s remains provisional until QR-04 is measured; jitter must not extend permission lifetime | Expiry behavior and stale-result count |
| Early refresh of hot keys | Reduce user-visible staleness | Refresh under old and new permission snapshots; never publish a restricted payload | Freshness and unauthorized-result count |
| Short-lived negative caching | Avoid repeated lookups for no accessible match | Never cache component failure as “no result”; never cache cross-role absence | False-abstention and existence-leak count |
| Permission-scoped Bloom/negative structures | Cheaply reject impossible permitted lookups | Build from post-access permitted records only; key by role/version/time; never expose restricted membership | Existence-leak tests across public/discover/read roles |
| Bounded LFU (committed); FIFO/LRU/size-aware as teaching/ablation alternatives | Bound memory under many keys with frequency-based eviction | Define capacity, oversized-entry rule, deterministic tie-break, and aging/frequency window; evict on permission/version change; no revoked content retained | Hit rate, evictions, work avoided, memory, p95, stale/unauthorized count; benefit measured only against baseline |
| Explicit version invalidation | Remove stale ownership, roster, approval, permission, or corrected-record answers | Invalidate on source, ownership, roster, approval, or permission change; revoke immediately | Invalidation latency and revoked-content parity tests |

Each cache design card must state: held data (only permitted derived passages/retrieval candidates, never complete answers, ownership/approval/permission decisions, or `UNAVAILABLE`), key contents (permission snapshot, query, role, time view, corpus/case version, index revision, approval/roster revision, mode), TTL/capacity, oversized-entry rule, deterministic LFU tie-break, aging/frequency window, injectable clock, invalidation trigger, concurrency scope, serve-time authorization, alternative rejected, failure risk, test, and measured benefit. Never cache `UNAVAILABLE`, grant access from cache, reuse stale privileged content, or expose restricted existence through cache, Bloom, refresh, counts, traces, UI, or export.

Required parity tests: Blue/Green at different times; two viewer roles; new ownership transfer; immediate permission revocation; approval grant/pending/revocation/wrong-action; roster change; source withdrawal/new version; new record after a negative lookup; backend outage; simultaneous identical requests; capacity overflow with oversized entries; deterministic LFU tie-break; TTL/injectable-clock expiry; observability counts (hits, misses, evictions, invalidations, underlying work).

### 8.3 LFU teaching note (concept only)

Use checkout as a small checkout counter with a three-slot display:

- FIFO evicts the passage placed on the display earliest, even if it is still requested often.
- LRU evicts the passage requested longest ago, so a recently requested passage wins even if it was rarely useful before.
- LFU evicts the passage with the fewest requests; if counts tie, a deterministic tie-break such as oldest insertion then `span_id` keeps results reproducible. Counting must have a window or aging policy so an old hot passage does not stay forever.
- Example: passage A was requested 10 times earlier this hour; passage B was requested twice just now. With equal current permission/version and a tie only if counts match, LFU keeps A while LRU keeps B. Neither policy fixes a permission revocation, a new registry version, or a backend timeout; invalidation, TTL, and honest `UNAVAILABLE` still apply.
- A shared Redis-like cache is not selected now. Introduce it only if a measured local cache is insufficient and a no-charge service is verified; otherwise an in-process bounded LFU is enough to teach and demonstrate the concept.

**Owner explanation prompt:** after the LFU phase is implemented, explain which passage would be evicted in the three-slot example, what happens when permissions change, and why a cache hit still requires authorization. Report hit rate, work avoided, p50/p95, memory, stale results, and unauthorized results under stated test conditions.
