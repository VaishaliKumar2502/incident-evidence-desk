# Decisions and business rules

**Status:** Phase 0 artifact for Steps 5 and 12. Updated 20 Dec 2026.
**Authority hierarchy:** later explicit owner decisions (this log) > root master plan > requirements annex. The original Module 14 scenario governs the separate course-obligation ledger; the playbook suggests methods only.

## 1. How to read this file

`CONFIRMED` = owner stated it explicitly or it is carried forward unchanged from the master plan. `PROPOSED` = reasonable fixture detail chosen here, needing review but not blocking work. `OPEN` = no evidence yet; must not be assumed.

## 2. Dated decision log (Step 12)

| ID | Date | Decision | Status | Supersedes / evidence |
| --- | --- | --- | --- | --- |
| D-01 | 20 Dec 2026 | **Canonical Blue/Green case:** a *signed Blue registry record valid until 03:00* supports Blue at 02:14; a *signed Green record effective at 03:00* supports Green at 03:10. The old Blue runbook alone never proves ownership. A **separate** case without the signed Blue registry record returns `INSUFFICIENT_EVIDENCE` at 02:14. | CONFIRMED | Owner message 20 Dec 2026. Supersedes `Incident_Evidence_Desk_Master_Plan.md:14` (runbook-only Blue) and disambiguates `Incident_Evidence_Desk_Requirements_v0.md:110` (C2 source unspecified). |
| D-02 | 20 Dec 2026 | One authoritative ownership registry with historical entries; at most one approved owner per service at any instant. Intervals are `[effective_from, effective_to)`. A validated transfer closes/supersedes the prior interval and starts the new one atomically. Reject overlapping approved intervals on write. Imported/corrupted overlap is invalid authoritative data → `NEEDS_REVIEW`, no chosen owner. | CONFIRMED | Owner message 20 Dec 2026. Extends annex `Incident_Evidence_Desk_Requirements_v0.md:4` B2 and §7. |
| D-03 | 20 Dec 2026 | Signature/provenance, business approval, structural validity, and factual correctness are distinct. Preserve signed history; record later corrections as new records rather than rewriting earlier evidence. Distinguish "what the registry said at incident time" from "what was learned later." | CONFIRMED | Owner message 20 Dec 2026. Extends annex §4 B3/B4 and §7. |
| D-04 | 20 Dec 2026 | **Discovery and content-read are separate permissions.** An authenticated on-call engineer who is authorized to discover but not read may receive `ACCESS_REQUIRED` with the approved wording only when policy explicitly permits discovery. A viewer without discovery permission must not learn existence, title, metadata, or a special status; use the generic `INSUFFICIENT_EVIDENCE` wording and never say "no record exists." Never derive an owner claim from unreadable content. Internal distinctions (`no_relevant_record_found`, `record_filtered_by_access`, `service_failure`) live only in a protected audit view. Failed retrieval → `UNAVAILABLE`. | CONFIRMED | Owner message 20 Dec 2026. Supersedes annex B6 ("no informative restricted excerpt") by adding the conditional disclosure path. |
| D-05 | 20 Dec 2026 | A sourced `checkout → payments` dependency does not establish that payments is failing. Assistant is read-only, uses synthetic data, and never executes or approves remediation. | CONFIRMED | Master plan §1/§2/§9; annex J1, C1, B7; prompt §2. |
| D-06 | 19 Dec 2026 | Public target: fresh question to the actual Python FastAPI pipeline, claim/evidence inspection, named evaluation run. Static case workspace and clearly labeled recorded replay are availability fallbacks only; replay alone does not meet the requirement. | CONFIRMED product target; hosting/model OPEN | Master plan §9; annex §9 Option B selection. |
| D-07 | 19–20 Dec 2026 | Absolute zero monetary cost: no paid AI, hosting, trials, payment-method requirement, or surprise charge. Verify eligibility/quotas before choosing; keep a versioned cost/quota ledger; no silent downgrade to replay. | CONFIRMED | Master plan §9; prompt §3. |
| D-08 | 20 Dec 2026 | Phase 0 is audited and delivered as 13 ordered artifacts; no Phase 1 stack announcement before feasibility evidence. | CONFIRMED | This work request. |
| D-09 | 20 Dec 2026 | Brief must be actionable: observed impact, upstream investigation leads, potentially affected downstream services, owner at T, current contact, accessible approved diagnostic steps, unresolved questions, and human decision/approval required before high-impact action. Each material claim carries its own evidence/status. Historical owner != current contact. Upstream/dependency != confirmed failure. Downstream potential != confirmed impact. Urgency never bypasses approval. Commander unreachable => documented escalation route only; no route => explicit gap; never invent emergency exception. | CONFIRMED | Owner message 20 Dec 2026. Extends D-01/D-04/D-05. |
| D-10 | 20 Dec 2026 | The portfolio **WILL include a real bounded LFU cache implementation** and a demonstrable test/measurement in the serving/reliability phase, after an uncached baseline and a working corpus/retrieval path. It is not required in the Phase 1 slice. The initial cached workload must be a defensible derived item such as permitted, versioned extracted passages or retrieval candidates; never complete incident answers, ownership decisions, approval decisions, permission decisions, or `UNAVAILABLE` responses. Capacity, oversized entries, deterministic tie-break, TTL, injectable clock, permission-scoped keys, per-request authorization, explicit invalidation, observability, and parity tests are required. A different workload needs recorded evidence before substitution. | CONFIRMED | Owner message 20 Dec 2026. Supersedes earlier "cache policy not selected/variable" wording as a product requirement; no implementation or measured benefit is claimed. |
| D-11 | 20 Dec 2026 | Phase 1 must test three zero-cost promises and keep each OPEN until verified: (1) a stranger can submit a fresh question to the actual FastAPI pipeline with zero charge, no trial/card requirement, and known limits; (2) packaged/derived/runtime data survives restart or is reproducibly rebuilt, with public approval/permission changes explicitly temporary or deliberately persistent; (3) any inference option has verified no-charge eligibility and quota behavior, including exhaustion and evidence-only/`UNAVAILABLE` fallback. A labeled replay is never proof of the live path. | CONFIRMED requirement; findings OPEN | Owner message 20 Dec 2026. Extends D-06/D-07. Spike evidence fields in `phase0-review.md` §13.5. |
| D-12 | 20 Dec 2026 | Authoritative registry, approval, roster, and permission records are the only source for owner-at-T, approval, current contact, and access. Keyword, vector, graph, and cache views are derived/rebuildable; each carries a monotonic source-revision watermark plus source IDs/versions/hashes and cannot override newer authority. "No answer cache" is not strong consistency; QR-04 ≤60 s is a source-freshness SLO, not a consistency guarantee. Stale authoritative/derived data fails closed for owner, approval, access, contact, and current-permitted diagnostics; authoritative conflict/invalid data → `NEEDS_REVIEW`; derived absence/failure → `UNAVAILABLE` or `INSUFFICIENT_EVIDENCE`. | CONFIRMED | Owner message 20 Dec 2026. Expands T-04/T-15–T-19; no database, streaming platform, or distributed infrastructure selected. |
| P-01 | 20 Dec 2026 | Concrete fictional role/permission fixture (§5.5) assigning discover/read rights. | PROPOSED — exact owner decision at Phase 0 exit | Derived from D-04; configurable fixture, no code impact. |
| P-02 | 20 Dec 2026 | Provisional numeric NFR targets in `docs/matrices.md` §7. | PROPOSED — baseline in Phase 1 | Explicitly not measured facts. |
| O-01 | — | Public live path: no-charge host, stranger submits fresh FastAPI question, no trial/card requirement, known limits, cold start, observed response and failure behavior. | OPEN → Phase 1 spike | D-06/D-11; master plan §9, annex §9. Replay is fallback only. |
| O-02 | — | Course examiner's interpretation of where ChromaDB/Neo4j/web/code/MCP must run. | OPEN | Master plan §8. |
| O-03 | 20 Dec 2026 | Exact discoverable routing-metadata fields permitted per role. | PROPOSED — exact owner decision at Phase 0 exit | Minimal fields in [`corpus-blueprint.md`](corpus-blueprint.md) §4 and §5.5; D-04 allows "limited metadata" but does not make these specific fields policy. |
| O-04 | — | Configured OpenCode coding-model charges/terms. | OPEN — owner check | Prompt §3; not verifiable from repo. |
| O-05 | — | Persistence: which corpus/index/session data is packaged, derived, or changed at runtime; restart behavior; whether public approval/permission edits are temporary and reset or deliberately persistent. | OPEN → Phase 1 spike | D-11; no persistence is claimed from fixtures on paper. |
| O-06 | — | Model feasibility: actual no-charge eligibility, quota behavior, fresh question, quota exhaustion, and declared evidence-only/`UNAVAILABLE` behavior. | OPEN → Phase 1 spike | D-07/D-11; no paid fallback and no silent replay. |

## 3. Source authority rules

| Claim type | Authoritative source | Non-authoritative / cannot settle it |
| --- | --- | --- |
| Owner at time T | Signed service-registry ownership event with `[effective_from, effective_to)` covering T | Runbook (procedure authority), chat note (unverified), published-time recency |
| Observed symptom at T | Authorized incident alert/telemetry event | Dependency edge (relationship only) |
| Diagnostic procedure at T | Approved runbook valid at T | Any runbook's mention of a rollback action |
| High-impact rollback approval | Incident-commander approval recorded against that specific incident | Runbook guidance, chat note, registry signature |
| Dependency `checkout → payments` | Source-backed graph edge with cited span(s) and validity | Inference from co-occurrence in time |
| Factual correctness of any record | Not guaranteed by signature/approval; needs human verification when disputed | Signature, approval, structural validity |

## 4. Status semantics (user-facing)

| Status | Meaning | Trigger |
| --- | --- | --- |
| `ANSWERED` | Every asserted claim is supported by accessible authoritative evidence | Sufficient evidence, no unresolved conflict |
| `NEEDS_REVIEW` | Accessible meaningful evidence conflicts, or authoritative data is invalid (e.g. imported overlap), or a human decision remains | Equal-authority overlap+disagree; corrupted import |
| `INSUFFICIENT_EVIDENCE` | No accessible authoritative support for this session | Missing record, or viewer lacks discovery permission (generic wording, no existence leak) |
| `ACCESS_REQUIRED` | Relevant record is discoverable to this role, but its contents are not readable; cannot verify | discover=yes, read=no, policy permits disclosure |
| `UNAVAILABLE` | A needed component failed | Retrieval/model/store timeout or error |

Claim-level status may differ from overall status: a brief can contain supported parts and unresolved parts simultaneously. Each material claim (observed impact, upstream investigation lead, downstream potential impact, owner-at-T, current contact, diagnostic step, approval) carries its own status/evidence; do not collapse them into one brief-level label.

**Overall roll-up rule:** if a needed component failed, the overall result is `UNAVAILABLE`; otherwise, if a relevant discoverable record is unreadable under policy, `ACCESS_REQUIRED`; otherwise, if an accessible conflict, invalid authoritative data, or required human decision remains, `NEEDS_REVIEW`; otherwise, if any requested material claim lacks accessible support, `INSUFFICIENT_EVIDENCE`; only if every asserted material claim is supported and no gating decision remains is the brief `ANSWERED`. Claim-level statuses remain visible, so an urgent brief can show `ANSWERED` route and diagnostics beside an `INSUFFICIENT_EVIDENCE` approval gap with an overall `NEEDS_REVIEW` without being falsely labeled simply answered.

## 5. Business rules (Step 5)

### 5.1 Time
- Four distinct clocks: `published_at` (when source issued), `effective_from/to` (valid time in the world), `recorded_at/ingested_at` (system-knowledge time), incident time `T` (query context).
- Never substitute `published_at` for `effective_from`.
- Two answer views: **as-known-at-T** (only records with `recorded_at <= T`, then valid-time filter) and **as-known-now** (includes later corrections). Label the view.

### 5.2 Ownership
- One authoritative registry; at most one approved owner per service at any instant; half-open intervals.
- Valid transfer: verify actor authorization, verify signature over canonical payload, verify required business approval, validate structure, then atomically close prior interval at `effective_from` and insert new interval. Reject any overlap on write.
- Overlap entering via import/defect: quarantine as invalid authoritative data, `NEEDS_REVIEW`, no chosen owner.
- Canonical case and separate missing-Blue case: D-01.

### 5.3 Approval and action
- Runbook = procedure guidance only; never incident-specific approval.
- Rollback requires incident-commander approval recorded against that incident. Urgency does not bypass approval.
- Use time-valid evidence for historical claims and the currently applicable approved procedure for an action proposed now.
- While review is pending, show supported facts and permitted diagnostic work only.
- If incident commander cannot be reached, show only a documented escalation route; if none documented, state the gap. Never invent an emergency exception.
- IC unreachability is not a discovery/read failure or a component outage: do not emit `ACCESS_REQUIRED` or `UNAVAILABLE` solely because the commander cannot be reached. Diagnostics may remain `ANSWERED`; the route claim is `ANSWERED` only with a documented route; an absent approval remains an explicit gap.
- Absent approval evidence makes the approval claim `INSUFFICIENT_EVIDENCE`; a pending human decision may make the overall brief `NEEDS_REVIEW`. High-impact action stays gated in both cases.
- Approval evidence states are distinct: absent, revoked, wrong incident, wrong action, or not applicable at the advice time all fail the approval claim (`INSUFFICIENT_EVIDENCE`); a recorded pending request is `NEEDS_REVIEW`; a signed record matching the incident, the proposed high-impact action, and the advice time supports an `ANSWERED` approval claim only. Historical approval may be shown as historical, never as current authority.
- Assistant never executes, approves, or recommends an unapproved high-impact action.

### 5.4 Correction and history
- Records/events are immutable and append-only; store original signed payload, signature, signer, approval ref, hash, `supersedes`/`corrects`, `recorded_at`, `learned_at`.
- A later correction is a new signed/approved pair of intervals that restores non-overlap; it never rewrites the old record.
- The UI must be able to show "registry at T said X; later correction says Y."

### 5.5 Discovery/read permission matrix (PROPOSED fixture P-01)
| Simulated role | Discover existence + limited routing metadata | Read contents | Coordinates access | Protected audit view |
| --- | --- | --- | --- | --- |
| Public visitor | No | No | No | No |
| Authenticated on-call engineer | Yes, only when policy explicitly permits that record | Per security label; restricted content No | No | No |
| Incident commander | Yes | Yes for incident-scoped records | Yes (requests/coordinates) | No |
| Authorized approver / domain owner | Yes | Yes for own domain | Grants per company policy | No |
| Auditor/reviewer | Yes | As authorized | No | Yes |

Discovery never implies read. All role switching is a **labeled simulation** enforced server-side; changing a browser value must not grant access. This is not enterprise authentication.

**Approved user-facing wording (discover=yes, read=no, policy permits):** "A relevant approved record exists, but I cannot use its contents to verify the owner for you. Contact the incident commander to request access or identify the authorized expert."

**Approved generic wording (no discovery permission / no accessible support):** "I cannot verify this from authoritative sources available to this session." Never add "no record exists."

**PROPOSED exact visibility for P-01/O-03 — not policy until owner confirms at Phase 0 exit:**

| Viewer case | May see | Must not see | Response |
| --- | --- | --- | --- |
| Discover=yes, read=no, policy permits disclosure | `record_kind` (`ownership`/`escalation`/`approval`), `service_id`, effective window, `version_id`, `security_label`, approved access-request route | Title, excerpt, owner name, contact, approval decision, dependency target, or any content-bearing field | `ACCESS_REQUIRED` with the approved wording above |
| No discover permission | Nothing about the record, including no existence, title, metadata, special status, count, cache key, Bloom membership, or refresh hint | All record signals | Generic `INSUFFICIENT_EVIDENCE` wording above |
| Authorized reader | Permitted source fields and exact permitted span only | Over-broad fields outside security label | Normal supported claims with citations |

### 5.6 Human handoff
`ACCESS_REQUIRED` and `NEEDS_REVIEW` hand off to the incident commander to coordinate an access request or expert review; the person authorized by company policy grants access. The assistant does not grant access itself.

### 5.7 Failure
Any needed component failure → `UNAVAILABLE` with an honest service error, never `INSUFFICIENT_EVIDENCE`.

### 5.8 Surface parity
Answer text, claim objects, citations, caches, traces/logs, counts/facets, UI, and exports obey the same redaction and status rules. Detailed access-filtering diagnostics appear only in the protected audit view.

### 5.9 Actionability and dependency meaning (D-09)
- **Observed impact** = symptom supported by authorized alert/telemetry/incident evidence.
- **Upstream cause to investigate** = sourced dependency/evidence suggests a plausible upstream cause; status is hypothesis/investigation lead, never confirmed failure without symptom evidence.
- **Potentially affected downstream** = sourced dependency shows possible blast radius; never confirmed impact/failure.
- **Historical owner at T** = time-valid registry owner for the incident moment; **current contact** = currently applicable authoritative roster/contact record. They may differ; each is a separate claim.
- **Permitted now** = approved diagnostic steps and supported facts that do not require high-impact approval.
- **Needs human authorization** = rollback/other high-impact action; requires recorded incident-commander approval. Urgency does not bypass.
- **Missing route/contact/procedure/approval** = explicit gap. Commander unreachable => show only documented escalation route; if none documented, say so; do not invent emergency exception.

### 5.10 Cache correctness requirements (requirements only; no cache exists yet)

| Change or condition | Required behavior | Acceptance check |
| --- | --- | --- |
| Source content/version change or withdrawal | Invalidate or bypass every derived passage, span, embedding, and retrieval candidate from the old version; new version needs a new key | Changed record does not return old excerpt in answer, citation, trace, or export |
| Ownership transfer or correction | Invalidate time/version-scoped derived data and keep `as-known-at-T` distinct from `as-known-now`; never reuse old ownership decision | Blue/Green boundary, transfer, and correction cases return exact spans and correct view |
| Roster or contact change | Invalidate current-contact derived data immediately | Next query does not page an old contact |
| Approval grant, pending decision, revocation, wrong-incident/wrong-action record, or time inapplicability | Invalidate approval-derived claims; revalidate incident, action, applicability, and permission on every served result | Absent/revoked/mismatched never becomes `rollback approved`; pending remains `NEEDS_REVIEW` |
| Permission revocation or security-label change | Immediate bypass/invalidate; authorization checked on every served result, not only on cache insert | Next request under old role cannot expose cached title, excerpt, metadata, count, or route |
| Reindex or index revision change | All derived index/cache entries require the new index revision in the key or are rebuilt | Old index cannot answer after reindex |
| Backend timeout or `UNAVAILABLE` | Never create a negative or answer cache entry; honest service error only | Outage injection returns `UNAVAILABLE`; next healthy request performs a fresh load |
| New record after a previous no-match | Any negative lookup must be scoped to role/time/version and short-lived; new permitted record becomes discoverable | Previously missing permitted source appears after insertion |
| Freshness distinction | Provisional source freshness target is ≤60 s (QR-04); permission revocation protection is immediate, not 60 s | Freshness test records source latency; revocation test asserts zero old-content reuse |

These are Phase 0 requirements and planned acceptance checks. They do not claim a cache, invalidation mechanism, or measurement exists.

### 5.11 Authoritative vs derived boundary (D-12)
- **Authoritative:** signed registry events, approval/revocation records, current roster, and permission snapshots. Only these decide owner-at-T, approval, contact, and access.
- **Derived:** keyword, vector, graph, search projection, and cache views. They are rebuildable aids, never a second authority.
- **Watermark rule:** each derived view records the newest authoritative revision it consumed plus source IDs/versions/content hashes. Before use, compare with the current authoritative revision; if behind or hash-mismatched, exclude/rebuild and fail closed. This prevents an old Blue index or cached approval from overriding Green or a revocation.
- **No-cache/freshness clarification:** removing the answer cache reduces stale surfaces; it does not make all layers strongly consistent. QR-04 ≤60 s is a source-freshness target, while permission revocation and newer authoritative revisions must take effect immediately at the authority gate.
- **Fail-closed claims:** owner-at-T, approval, access, current contact, and current permitted diagnostics. Stale conflict/invalid authority → `NEEDS_REVIEW`; missing derived support → `INSUFFICIENT_EVIDENCE`; component failure → `UNAVAILABLE`.

## 6. Exercise (self-check before reading model answer)

1. A signed registry interval `[01:00, 03:00)` says Blue; signed `[03:00, +∞)` says Green. What is the owner at 02:59 and at 03:00, and why is this not a conflict?
2. An imported record `[02:30, 04:00)` overlaps both. What status and what must we not do?
3. An on-call engineer may discover a restricted runbook but not read it. State the exact allowed response and one forbidden sentence.
4. A public visitor triggers the same restricted record. State the allowed response and why `ACCESS_REQUIRED` would be wrong.

**Model answer:** (1) Blue at 02:59, Green at 03:00; half-open intervals partition the instant, so no overlap and no conflict. (2) `NEEDS_REVIEW`; quarantine invalid authoritative data and do not choose an owner. (3) Use the approved `ACCESS_REQUIRED` wording; forbidden: any owner inference or content snippet. (4) Generic `INSUFFICIENT_EVIDENCE` wording; `ACCESS_REQUIRED` would reveal existence to a viewer without discovery permission.
