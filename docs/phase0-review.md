# Phase 0 review: problem, tradeoffs, scope, contradictions, exit checkpoint

**Status:** Phase 0 artifact for Steps 1, 9, 11, 13. Updated 20 Dec 2026 with D-10/D-11/D-12 contract, fixture, cache-correctness, and Phase 1 spike reconciliation.
**Gate:** documentation artifacts were drafted 20–21 Dec 2026; owner review remains open in §14. Phase 1 local slice was later executed in isolated `.venv` on 22 Dec 2026 (`49 passed, 1 warning`; `ruff All checks passed!`), but public live path, hosted restart persistence, and real optional-inference account eligibility remain BLOCKED/UNVERIFIED. Historical "no verified test result" statements in this file are dated context, not current local status.

## Learning resources actually inspected (Part I of the Jam with AI guide)

| Concept | Resource | What was inspected | Claim |
| --- | --- | --- | --- |
| Guide map | https://jamwithai.substack.com/p/system-design-for-engineers-all-concepts | Full index page fetched; 17 parts, 162 concepts; published 12 Nov 2026 by S. Khosravi Jam and S. Ladhwe | Learning map only |
| #1 Approach | [GFG: Steps to Solve a System Design Interview Problem](https://www.geeksforgeeks.org/system-design/how-to-answer-a-system-design-interview-problem/) (updated 17 Dec 2026) | Read full text: 10 steps; clarify functional/NFR requirements → estimate capacity → HLD → DB design → API → deep dive → scalability → reliability → bottlenecks → final review | We apply steps 1–2 in Phase 0; steps 3–10 are Phase 1+ |
| #2 NFR | [GFG: Non-FunctionalRequirement](https://www.geeksforgeeks.org/system-design/what-are-non-functional-requirements-in-system-design-examples-definition/) (updated 19 Jun 2026) | Read full text: NFRs are measurable quality attributes; performance, scalability, availability, reliability, security, usability, maintainability, portability | Structures `docs/matrices.md` §7 |
| #3 Tradeoffs | [GFG: Tradeoffs in System Design](https://www.geeksforgeeks.org/system-design/tradeoffs-in-system-design/) (updated 23 Jul 2025) | Read full text: named pairs (consistency vs availability, strong vs eventual, SQL vs NoSQL, monolith vs microservices, latency vs throughput, performance vs cost) | Structures §9; generic article, product-specific evidence still needed |
| #4 Estimation | [GFG: Back of the Envelope Estimation](https://www.geeksforgeeks.org/system-design/back-of-the-envelope-estimation-in-system-design/) (updated 19 Jan 2026) | Read full text: define parameters → calculate → convert → overhead → feasibility → interpretation → limitations | Structures `docs/estimates.md` |

**Not inspected:** the linked YouTube videos for #1–#4. No transcript was fetched and nothing was watched; no method is attributed to them. If a lesson requires a video, request its transcript explicitly.

---

## 1. Problem, user decision, success outcome, scope (Step 1)

**Plain problem:** At a fictional SaaS company, checkout fails at 02:14 EU. The on-call engineer needs an actionable, evidence-backed brief: observed impact; upstream causes to investigate; potentially affected downstream services; owner at incident time; current contact from an authoritative roster; accessible approved diagnostic steps; unresolved questions; and any human decision or approval required before a high-impact action. Evidence is versioned, scattered, conflicting, future-dated, corrected later, or restricted. A fluent answer with a citation is not enough.

**Primary user decision:** "What is happening, what is safe to do now, who do I contact, and what still needs human authorization — based only on evidence I am allowed to see?"

**Success outcome:** a person makes a better next decision: supported facts and permitted diagnostics now, clear gaps, correct owner-at-T/current contact when evidenced, and honest `NEEDS_REVIEW`/`INSUFFICIENT_EVIDENCE`/`ACCESS_REQUIRED`/`UNAVAILABLE` with the right human handoff — with no restricted content exposed and no unapproved action implied.

**Scope:** read-only decision support, synthetic records, simulated roles, claim-level provenance, time/authority/access rules, actionability rules (D-09), evaluation evidence. Public live FastAPI target + labeled replay fallback (D-06). Not real authN/Z, not remediation, not enterprise production, no live telemetry integration claimed.

**Evidence:** master plan §1–§2 and §9 (v2.4); annex §1–§2, §3.5, and §9; D-01–D-12 in [`decisions.md`](decisions.md).
**Historical contradiction resolved:** an earlier v2.0 master plan used a runbook-only Blue; D-01 added a signed Blue registry record to the canonical case. The current v2.4 master plan §1/§16 already reflects this. Runbook-only Blue remains a separate `INSUFFICIENT_EVIDENCE` case (C5).
**Assumption:** "success" is defined qualitatively until Phase 1 baselines numeric targets.

**Exercise:** In one sentence, why is "answer with a citation" not the success outcome? *Model answer:* A citation can point to the wrong authority or a future-effective record, so the outcome must be decision correctness and honest status, not fluency.

**Status:** COMPLETE — artifact exists; the historical runbook-only contradiction is superseded and the current master plan aligns with D-01.

---

## 9. Tradeoff and risk register (Step 9)

The GFG tradeoffs article lists generic pairs; below, each pair is made product-specific with the evidence that would settle it. Stances are provisional, not final stack announcements.

### 9.0 Coverage audit of T-01–T-12

| Requested tradeoff | Coverage in T-01–T-12 | Audit result |
| --- | --- | --- |
| Relational SQL vs document/NoSQL vs specialized vector/graph storage | T-07 names "single relational" vs "dedicated vector + graph" but omits document/NoSQL and does not separate storage engine from authoritative-versus-derived record shape | **PARTIAL** |
| Batch rebuild vs incremental/event-driven ingestion | T-14 covers persistence state, and the corpus blueprint covers phase boundaries, but neither compares rebuild cadence, ordering, idempotency, or streaming cost | **ABSENT** |
| Authoritative write consistency vs eventual derived-index freshness | T-04 says "strong freshness, no answer cache initially" but does not define authoritative state, derived views, watermarks, or the difference between consistency and a freshness SLO | **PARTIAL / MISLEADING** |
| Normalized authoritative records vs denormalized search projections | T-07 conflates database engine with record shape; no row/projection split, rebuild rule, or dual-authority risk is stated | **ABSENT** |
| Correctness/freshness vs availability during outages | T-04/T-10/T-12 and R3/R6 mention freshness, replay, and cost, but do not say which claims must fail closed when authoritative or derived data is stale | **PARTIAL** |

No requested tradeoff is fully covered by T-01–T-12. T-15–T-19 below expand this same register with project-specific cards; they are not a second register or final stack decisions.

| ID | Choice | Option A | Option B | Provisional stance | Evidence that settles it | Risk if wrong |
| --- | --- | --- | --- | --- | --- | --- |
| T-01 | Retrieval baseline | Exact/full-text + deterministic rules | Embeddings + hybrid + graph from start | A first, measure B on same cases | Recall@k/MRR and claim support on §10 cases | Complexity without gain |
| T-02 | Valid-time handling | `published_at` recency | `effective_from/to` + authority | B (D-02) | C2/C3/C15/C16 | Wrong owner at incident time |
| T-03 | Registry writes | Mutable current row | Append-only signed events + atomic transfer | B (D-02/D-03) | Transfer/correction/overlap tests | History loss, overlap |
| T-04 | Consistency vs availability | Eventual answer cache | No answer cache + immediate authoritative checks | Separate authoritative consistency from derived freshness; "no answer cache" is **not** strong consistency, and QR-04 ≤60 s is a source-freshness target only | Watermark/stale-view tests, QR-04, outage injections | Stale owner/approval presented as fresh |
| T-05 | Access model | Filter after generation | Server-side gate before retrieval/context/response | B (D-04) | A1–A4 surface-parity tests | Restricted exposure |
| T-06 | Discovery disclosure | Never reveal existence | Conditional `ACCESS_REQUIRED` per D-04 | Conditional, with generic wording for no-discover | A1/A2 tests + policy confirmation (P-01) | Existence leak or unhelpful abstention |
| T-07 | Storage engine | Single relational store | Dedicated vector + graph stores | Decide from measured need + O-02; T-15 separates engine from record shape | Phase 3 ablation + O-02 clarification | Unverifiable course evidence or ops burden |
| T-08 | Generation | Deterministic structured claims | Free/local LLM synthesis | Deterministic first; optional model only if verified free | Quality gain vs D-07 zero cost | Hallucination or surprise charge |
| T-09 | Orchestration | Explicit Python state machine | Bounded LangGraph | Explicit first; LangGraph for course evidence | Branch/failure trace comparison (FR-17) | Unnecessary framework |
| T-10 | Public runtime | Static replay only | Live FastAPI + labeled replay | Live target (D-06), feasibility unproven | Phase 1 spike (O-01) | Unmet live requirement |
| T-11 | Latency vs throughput | Single process, low concurrency | Multiple workers/queue | Single process; estimates show <1 in-flight at peak | Measured p95 and peak concurrency | Overengineering |
| T-12 | Cost vs performance | Paid fast inference | Free/local with fallback | Free/local only | Verified quotas/eligibility | Zero-cost violation |
| T-13 | Cache eviction | FIFO/LRU by recency | Bounded LFU by frequency | LFU required after uncached baseline (D-10); FIFO/LRU remain teaching alternatives | Capacity/oversized/tie-break/ aging/TTL parity tests and measured hit rate/work avoidance | Misleading benefit claim, stale or unauthorized hit |
| T-14 | Persistence | Everything temporary/resets | Some runtime edits persist | OPEN → Phase 1 spike | E5 restart/rebuild evidence with explicit public-edit behavior | Public demo changes survive unexpectedly or cannot be reproduced |
| T-15 | Storage shape | Normalized authoritative records | Document/NoSQL self-contained records; specialized vector/graph indexes | Normalized immutable authority first; derived specialized indexes only on measured need/course evidence; no DB selected now | 50-record estimate, Phase 2 timing, Phase 3 ablation, O-02 | Premature infrastructure or unmet course evidence |
| T-16 | Ingestion cadence | Full batch rebuild | Incremental/event-driven updates | Batch rebuild first with version/watermark; incremental only if rebuild/freshness gap is measured | E8 rebuild timing and out-of-order/duplicate-event tests | Stale checkout owner/approval or needless streaming platform |
| T-17 | Consistency boundary | Strong consistency everywhere | Strong authoritative writes + eventual derived views gated by version/watermark | Authoritative writes validated before publish; derived views may lag but cannot answer past their watermark | Stale Blue index after Green/approval-revocation test | Treating no-cache or 60 s freshness as strong consistency |
| T-18 | Record shape | Normalized authoritative records | Rebuildable denormalized search projections | Normalized source of truth; denormalized projections carry source IDs/hashes/watermark and never become authority | Projection/source parity + exact-span citation tests | Dual authority, update anomalies, stale citations |
| T-19 | Correctness vs availability | Serve last known view | Fail closed on stale authoritative/derived state | Fail closed for owner/approval/access/contact; derived failure maps to `UNAVAILABLE`/`INSUFFICIENT_EVIDENCE`; replay is fallback only | Stale-watermark + outage injections in Phases 5/8 | Fresh-sounding wrong answer during outage |

**Consistency boundary rule (D-12):** Authoritative registry, approval, roster, and permission records are the only authority for owner-at-T, approval, current contact, and access. Keyword, vector, graph, and cache views are **derived** and rebuildable. A derived view carries a monotonic source-revision watermark (the newest authoritative revision it consumed) plus source IDs/versions/content hashes; before use, compare it with the current authoritative revision and exclude/rebuild if behind. This is how an older Blue index or cached approval cannot silently override a newer Green event or revocation. "No answer cache" removes one stale layer; a ≤60 s QR-04 source-freshness target is an SLO, not proof of strong consistency across authoritative and derived layers.

### 9.1 Project-specific decision cards (expanding T-15–T-19)

These cards expand the same register. Teach one when its phase begins; do not select a database, build a streaming platform, or add distributed infrastructure solely to demonstrate vocabulary.

**T-15 — Phase 2/3 storage shape (checkout ownership and approval).**
- **Requirement/data:** at `INC-104` T=02:14/03:10, the answer must resolve signed `S-REG-BLUE-001`/`S-REG-GREEN-002`, `S-APR-RB-INC104-GRANTED`/`S-APR-RB-INC104-REVOKED`, and `S-ROSTER-NOW-v3` to exact versions/spans; `S-ALT-CHECKOUT-0214` and dependency edges support different claims.
- **Plain alternatives:** normalized authoritative records store one versioned fact once (owner event, approval event, roster row); document/NoSQL self-contained records group related text; vector/graph stores are specialized derived indexes for similarity and sourced relations.
- **Tradeoffs/failure:** normalized authority avoids duplicated truth but needs reconciliation; documents ease varied formats but can duplicate facts; vector/graph aid retrieval but add rebuild/ops and can become stale. Current evidence is ~50 records/8 services and no measured retrieval gain, so specialized infra is not justified yet; no paid service is implied.
- **Provisional choice:** immutable normalized authoritative records first; add derived vector/graph indexes only if Phase 3 ablation and O-02 course evidence justify them. No database is selected here.
- **Decide/reverse:** phase 2 timing plus phase 3 recall/latency and O-02. Reverse only with measured benefit or a binding course requirement, recording the operational cost.
- **Fail closed:** ownership, approval, access, contact, and current-permitted-diagnostic claims if authority is missing or stale; a derived index never supplies them.

**T-16 — Phase 2 ingestion cadence (Blue→Green transfer and approval revocation).**
- **Requirement/data:** Green effective 03:00 must reach the 03:10 checkout ownership answer; a signed approval revocation before 02:30 must stop a 02:30 rollback claim. Every derived keyword/vector/graph view must either reflect those changes or be gated out.
- **Plain alternatives:** batch rebuild recomputes all derived views as one reproducible unit; incremental/event-driven ingestion applies each changed event as it arrives.
- **Tradeoffs/failure:** batch is simple and reproducible for this corpus but leaves a lag window; incremental is fresher but needs ordering, idempotency, replay, and partial-failure handling. A zero-cost constraint does not justify a streaming platform before evidence. Failure modes are missed events, out-of-order events, and half-updated projections.
- **Provisional choice:** batch rebuild with a recorded watermark; move to incremental only if measured rebuild time or QR-04 misses are unacceptable.
- **Decide/reverse:** E8 rebuild timing plus duplicate/out-of-order event injections in Phase 2. Reverse with recorded evidence and a rollback/rebuild procedure.
- **Fail closed:** owner-at-T, approval, permission, and current contact when authoritative change is newer than the derived watermark; no old Blue owner or revoked approval.

**T-17 — Phase 2/4 consistency boundary (authoritative vs derived).**
- **Requirement/data:** registry/approval/roster/permission writes are authoritative; keyword/vector/graph/cache entries are derived. The checkout brief may show as-known-at-T and as-known-now, but must not mix an old derived view into either without labeling.
- **Plain alternatives:** strong consistency everywhere means all layers immediately agree; strong authoritative writes plus eventual derived views means the source is validated before publish while indexes catch up behind a watermark.
- **Tradeoffs/failure:** strong everywhere is costly and unnecessary for a 50-record synthetic demo; eventual derived views are cheap but can lag. No answer cache does **not** prove strong consistency, and 60 s is a freshness target, not a consistency guarantee. Failure mode is an older derived view overriding newer authority; watermarks, source hashes, and per-request authorization prevent it.
- **Provisional choice:** single-writer append-only authoritative fixture writes validated before publish; derived views stamped with source revisions/hashes and gated by watermark. Do not claim cross-layer strong consistency.
- **Decide/reverse:** stale-Blue-index-after-Green and approval-revocation tests in Phases 2/4. Reverse only if the product requires immediate derived freshness and a measured path supports it.
- **Fail closed:** ownership, approval, access, and current contact; authoritative conflict/invalid overlap → `NEEDS_REVIEW`; stale derived data supplies no claim.

**T-18 — Phase 2/3 record shape (authority vs search projection).**
- **Requirement/data:** an ownership event stores `service_id`, owner, `[effective_from, effective_to)`, signature and version; a dependency edge cites its source spans; a roster row supplies current contact. A search projection may flatten these for retrieval but must point back to exact spans.
- **Plain alternatives:** normalized authoritative records keep each fact once and reconcile at query time; denormalized search projections pre-join text and fields for faster matching.
- **Tradeoffs/failure:** normalized avoids update anomalies; denormalized is faster but can drift or become a second authority. At current volume, performance does not justify denormalization for its own sake; ops cost is rebuild/parity testing.
- **Provisional choice:** normalized authoritative records; rebuildable denormalized projections carry `source_id/version_id/span_id/content_hash` and a watermark, never independent authority.
- **Decide/reverse:** Phase 3 retrieval gain with exact-span parity tests. Reverse only if measured gain is material and all citation/authority parity tests pass.
- **Fail closed:** ownership, approval, access, contact, and permitted diagnostics when the projection is stale or cannot resolve to an authoritative span; dependency claims also fail if their cited span is missing.

**T-19 — Phase 5/8 correctness vs availability (urgent checkout outage).**
- **Requirement/data:** urgent `INC-104`, IC unreachable, rollback runbook present, no/revoked approval, and a retrieval/index/cache failure or stale watermark.
- **Plain alternatives:** serve the last known view keeps the UI responsive; fail closed refuses authoritative claims when data is stale or unavailable and exposes honest gaps.
- **Tradeoffs/failure:** serve-last-known risks stale owner, stale approval, or restricted exposure; fail-closed may show `UNAVAILABLE`/`INSUFFICIENT_EVIDENCE` but protects decisions. Zero-cost rules out active-active duplication as a default; ops cost is honest status messaging and labeled replay, not a second authority.
- **Provisional choice:** fail closed for authoritative claims; derived absence maps to `UNAVAILABLE` or `INSUFFICIENT_EVIDENCE`; permitted diagnostics only from a valid, watermarked runbook; replay is visibly a fallback.
- **Decide/reverse:** stale-watermark and outage injections in Phases 5/8 record correct status and availability cost. Reverse only with explicit owner risk acceptance and evidence.
- **Fail closed:** owner-at-T, approval, access, contact, and escalation route when stale; IC unreachability is never `ACCESS_REQUIRED` or `UNAVAILABLE` by itself, and a stale runbook never creates rollback approval.

**Risk register (top):** R1 wrong owner from stale/future record → interval tests; R2 restricted exposure across surfaces → parity tests; R3 fabricated source on failure → failure injections; R4 unapproved rollback claim → forbidden-claim tests; R5 replay mislabeled as live → mode label in UI/trace; R6 zero-cost breach → provider verification ledger; R7 course component unrun → course ledger tracked honestly; R8 LFU cache stale/unauthorized hit → invalidation, serve-time authorization, and parity tests; R9 persistence surprise → E5 spike with explicit temporary/persistent declaration; R10 stale derived view overriding newer authority → watermark gate tests; R11 denormalized projection drift → source/span parity tests.

**Exercise:** Which evidence settles T-15–T-19, and what must not be claimed before it? *Model answer:* Phase 2/3 timing, recall/latency, stale-watermark, and outage injections plus O-02/O-04 verification. Until then these are provisional stances; no database, streaming platform, distributed infrastructure, strong cross-layer consistency, or availability guarantee is established.

**Status:** COMPLETE for Phase 0 — original T-01–T-12 audited, T-13–T-19 recorded as product-specific provisional stances with deciding experiments; no final stack announced.

---

## 11. First working slice vs final portfolio scope (Step 11)

### 11.1 First working slice (Phase 1, minimal)
A local FastAPI endpoint implementing annex §3.5's logical request fields (`question`, incident/service, timezone-explicit `incident_time`, simulated `viewer`, `view`, optional action time/proposed action) and returning a typed brief with claim objects: claim text/type/status/label, exact permitted evidence spans, relevant times, hypothesis label, and safe next step. Fixtures must include: signed Blue `[…,03:00)`, signed Green `[03:00,+∞)`, a runbook-only Blue case, one restricted record, one alert+dependency case, and an injectable retrieval failure. Tests assert C2/C3/C5/C7/C8/C10 from `docs/matrices.md` §10. No vector DB, graph DB, LLM, cache, queue, or public host in the slice. This is a vertical slice for rules, not the final stack.

### 11.2 Final portfolio scope (later phases)
Polished responsive UI; claim/evidence drilldown; timeline; named evaluation dashboard; lexical→vector/graph/hybrid/rerank comparisons; bounded LangGraph tools; Langfuse-style redacted traces; Promptfoo 30+ cases; RAGAS report with honest limitations; safety scorecard; zero-cost public live FastAPI plus labeled replay; production-style runbook. Each item gated by its own phase, not promised now.

### 11.3 Dependencies and ordering
Rules/cases (Phase 0) → baseline design + feasibility (Phase 1) → ingestion (2) → retrieval/ablation (3) → reasoning/reconciliation (4) → workflow/API (5) → UI (6) → eval/QA (7) → reliability/LFU (8) → publish/rehearsal (9). Course components with unclear public-hosting requirements (O-02) are evidenced locally if needed.

### 11.4 Course obligation ledger (from master plan §8; unchanged)
| Course item | Proposed proof | Phase |
| --- | --- | --- |
| Multi-format ingest, ChromaDB, Neo4j, hybrid retrieval, reranking | Index fixtures, cited edges, ablation report | 2–4 |
| LangGraph + safe web/query/Python/MCP tool examples | Bounded workflow, tool contracts, failure cases | 5 |
| Input/PII/injection/grounding/output guardrails | Threat cases, auth/claim checks | 3–8 |
| FastAPI, sessions, Langfuse, cache, model routing | Local runnable system, redacted traces, bounded LFU after uncached baseline, measured routing | 5–8 |
| Promptfoo 30+, RAGAS report, safety scorecard | Versioned datasets/artifacts, stated limitations | 7–8 |
| Performance/load, GitHub, architecture docs, deployment | Named run, runbook, demo, source | 8–10 |
| Added portfolio UI | Evidence-first workspace + evaluation dashboard | 6–10 |

### 11.5 Zero-cost constraint
Absolute: no paid AI/hosting/trials/payment method/surprise charge (D-07). Public path, persistence behavior, provider eligibility, quotas, signup requirements, exhaustion, and limits must be verified in Phase 1 spikes (D-11; O-01, O-05, O-06). Record each claim's source/date/command/result/limitation/decision in a versioned cost/quota ledger. Replay is fallback only. OpenCode coding-model charges are a separate owner check (O-04).

### 11.6 LFU concept preview before the Phase 8 slice

The Phase 8 cache slice must first teach the concept using checkout passages: FIFO evicts the oldest inserted passage, LRU evicts the least recently requested passage, and LFU evicts the least frequently requested passage with a deterministic tie-break. Counts need a window or aging policy; TTL and invalidation still matter because a frequent passage can become stale or unauthorized. The full three-slot example and cache design card are in [`corpus-blueprint.md`](corpus-blueprint.md) §8.3. D-10 commits to bounded LFU, not to a technology, TTL number, capacity number, or measured benefit.

**Exercise:** Why is the slice deterministic rather than LLM-first? *Model answer:* The correctness risks (time, authority, access, failure) are rule-based; a deterministic slice can be tested exactly, and a model can be added only if it improves measured quality within zero cost.

### 11.7 Tradeoff teaching order

Teach one card at a time, using the checkout incident, and stop after each one until its phase begins:

- **Phase 2 start:** T-15 storage shape, then T-16 ingestion cadence, then T-17 authoritative vs derived consistency, then T-18 normalized records vs search projections. Use `S-REG-BLUE-001`/`S-REG-GREEN-002` and `S-APR-RB-INC104-GRANTED`/`S-APR-RB-INC104-REVOKED`; introduce watermarks as "the newest source revision a derived view has consumed."
- **Phase 3 start:** revisit T-15/T-18 only with measured retrieval evidence; explain vector/graph stores as derived indexes, not authorities, and never select a DB just to demonstrate vocabulary.
- **Phase 5 start:** T-19 fail-closed availability with the urgent checkout, unreachable commander, and stale-watermark/outage cases.
- **Phase 8 start:** T-13 LFU together with T-19 again; show that permission revocation and newer authoritative revisions override cache hits.

**Status:** COMPLETE — slice, final scope, dependencies, course ledger, constraint, and phased tradeoff teaching order recorded without claiming any unbuilt item.

---

## 13. Phase 0 review: contradictions, missing evidence, provisional targets, open questions, Phase 1 experiments (Step 13)

### 13.1 Contradictions and resolutions
| # | Location | Conflict | Resolution |
| --- | --- | --- | --- |
| C-1 | Historical v2.0 `Incident_Evidence_Desk_Master_Plan.md:14` vs D-01; current v2.4 master plan §1/§16 | Older copy used runbook-only Blue; current plan and D-01 use signed Blue registry | Resolved: D-01 governs; current master plan already aligns. Runbook-only Blue remains separate C5 `INSUFFICIENT_EVIDENCE` case. No current contradiction remains |
| C-2 | `Incident_Evidence_Desk_Requirements_v0.md:110` C2 | "Blue valid until 03:00" does not name source type | D-01: signed Blue registry event; annex C2 clarified, not overwritten |
| C-3 | Annex B6 vs D-04 | B6 offered no informative restricted excerpt vs conditional `ACCESS_REQUIRED` | D-04 governs with exact wording and no-discover silence |
| C-4 | Annex §6 "no invented performance promise" vs need for testable NFRs | Numeric targets absent | Provisional P-02 targets recorded as unmeasured; baseline in Phase 1 |
| C-5 | Master plan §8/course vs portfolio UI | UI not in deliverables list vs added portfolio requirement | Kept as separate portfolio item; course ledger preserved |
| C-6 | README_START_HERE.md:3 referenced a missing prompt file | `OpenCode_Project_Mentor_Prompt.md` absent at first audit | File now present (read 56 lines); no blocker |
| C-7 | Earlier "final LFU not selected" / "eviction policy not selected" wording vs D-10 | Cache policy appeared undecided while portfolio requires demonstrated LFU | Resolved: D-10 commits to bounded LFU in the serving/reliability phase after baseline; D-10 is a requirement, not an implementation claim. Technology, TTL, capacity, and measured benefit remain OPEN |

### 13.2 Missing evidence (must not be asserted)
No measured latency, recall, support score, quota, price, provider eligibility, deployment URL, persistence behavior, cache hit/eviction result, test result, or production SLO exists. LFU is a confirmed requirement but no cache is implemented. RAGAS/Promptfoo/Langfuse artifacts are Phase 8+. The linked Part I videos were not inspected. O-01/O-02/O-04/O-05/O-06 remain open. O-03/P-01 visibility is DECIDED (21 Dec 2026) and must not be re-requested.

### 13.3 Provisional targets (not promises)
p95 ≤ 3 s; freshness ≤ 60 s; 0 restricted exposures on synthetic set; 70/30 dev/held-out split; trace retention cap; single-process sufficiency. All recorded as DRAFT in `docs/matrices.md` §7 and `docs/estimates.md`.

### 13.4 Open questions and owners (non-blocking unless marked)
| ID | Question | Owner | Next step | Blocker? |
| --- | --- | --- | --- | --- |
| O-01 | Public live FastAPI path: no-charge host, fresh stranger request, no trial/card, cold start, observed response/failure | Owner + Phase 1 E4 | Official-source verification, measured endpoint; replay remains fallback | Deferred → Phase 1 (blocks public claim, not local slice) |
| O-02 | Course examiner interpretation of where named components run | Owner/instructor | Ask instructor; evidence locally if needed | Deferred |
| O-03 | Exact permitted discoverable routing-metadata fields | Owner | **DECIDED 21 Dec 2026:** minimal record kind, known/allowed service association, permitted access-request route; no version/window/title/content/approval result; no-discover silence. Apply in build; do not re-request | Closed — owner decided |
| O-04 | OpenCode coding-model charges | Owner | Check provider terms separately | Deferred |
| O-05 | Persistence: packaged/derived/runtime data, restart/rebuild, temporary vs persistent public approval/permission edits | Phase 1 E5 | Record fixture behavior and restart evidence | Deferred → Phase 1 |
| O-06 | Model feasibility: no-charge eligibility, fresh question, quotas/exhaustion, evidence-only/`UNAVAILABLE` behavior | Phase 1 E6 | Official-source verification and recorded run | Deferred → Phase 1 |
| P-01 | Role/permission fixture values | Owner | **DECIDED 21 Dec 2026** with O-03 in `docs/phase1-design-decisions.md` §6; enforce server-side as labeled simulation | Closed — owner decided |

### 13.5 Precise Phase 1 experiments
1. **E1 — Interval rules:** implement `resolve_owner(events, T)`; tests C2, C3, C15, C16, overlap rejection, correction views. Success: all pass with exact spans.
2. **E2 — Access gate:** server-side discover/read fixtures; tests C7–C9, C24a–C24c plus surface parity (answer, citation, cache stub, trace, counts, UI stub, export). Success: no restricted content or existence signal in any surface.
3. **E3 — Failure mapping:** injected retrieval timeout → C10 `UNAVAILABLE`. Success: no fabricated citation, no mislabel, no negative cache entry.
4. **E4 — Public-path spike:** minimal FastAPI `/ask` reached by a fresh question from a stranger on a candidate no-charge path. Record p50/p95, cold start, and failure behavior; verify no trial/card from official sources. Success: request actually reaches the Python pipeline; otherwise record measured blocker and options.
5. **E5 — Persistence spike:** document what is packaged, derived, or changed at runtime; restart/rebuild behavior; whether public approval/permission edits are temporary and reset or deliberately persistent. Success: observed behavior matches the declaration.
6. **E6 — Model feasibility spike:** verify no-charge eligibility and quotas, submit a fresh question, exhaust quotas in a controlled test, and confirm evidence-only/`UNAVAILABLE` behavior. Success: no paid fallback, no silent replay, and honest exhaustion message.
7. **E7 — Baseline retrieval:** exact/lexical recall@k on §10 cases before any embedding/graph work. Success: denominators recorded; gains compared later on identical cases.
8. **E8 — Phase 2 ingestion/watermark follow-up:** rebuild all derived views after the Blue→Green transfer and approval revocation; record rebuild duration, latest consumed authoritative revision/watermark, and query results before/after; inject duplicate and out-of-order events. Success: a stale view is excluded and no old owner/revoked approval is returned; this decides whether batch rebuild remains sufficient for T-16.

**Phase 1 spike ledger — all OPEN until evidenced:**

| Spike | Eligibility/source claim | Date checked | Command/request | Observed result | Limitation | Decision |
| --- | --- | --- | --- | --- | --- | --- |
| E4 public path | NOT VERIFIED | — | Fresh stranger request to live FastAPI | NOT RUN | Local slice cannot prove public reachability | OPEN |
| E5 persistence | NOT VERIFIED | — | Restart/rebuild after runtime edit | NOT RUN | Paper fixtures do not establish runtime behavior | OPEN |
| E6 model feasibility | NOT VERIFIED | — | Fresh question + quota exhaustion test | NOT RUN | Payment/eligibility terms not verified | OPEN |

**Exercise:** Which Phase 1 experiment can proceed without O-01, and why is E8 not a Phase 1 spike? *Model answer:* E1–E3 and E5–E7 are local and unblocked; E4's public claim depends on live-path verification, and E6's model claim depends on no-charge evidence. E8 needs the Phase 2 corpus/loaders, so it decides batch vs incremental ingestion later. A local `/ask` can still be built while E4 remains OPEN.

**Status:** DRAFT for gate only — content complete, but Phase 0 cannot be declared complete until §14 review passes; E4–E6 remain OPEN and no Phase 1 result is claimed.

---

## 14. Phase 0 exit checkpoint (all 13 steps)

| Step | Status | Exact file/section | Evidence | Remaining issue |
| --- | --- | --- | --- | --- |
| 1 Problem, decision, success, scope | COMPLETE | `docs/phase0-review.md` §1 | Master plan §1–2/§9 (v2.4), D-01–D-12 | Qualitative success until Phase 1 baseline |
| 2 Stakeholders, journeys | COMPLETE | `docs/matrices.md` §2 | Annex §3 J1–J4, extended J5–J7 | Apply DECIDED O-03/P-01 in build |
| 3 Scenarios | COMPLETE | `docs/matrices.md` §3 | N/B/X/M/A/K/I/O catalogue incl. P4/A5 | None blocking |
| 4 Boundary, source inventory | COMPLETE | `docs/matrices.md` §4 + [`docs/corpus-blueprint.md`](corpus-blueprint.md) | Master plan §4/§7, annex §7, planned source IDs and DATA/CACHE boundaries; D-10 cache correctness | Apply DECIDED O-03 metadata in build |
| 5 Business rules | COMPLETE | `docs/decisions.md` §2/§5 | D-01–D-12, annex §4/§3.5 | Apply DECIDED P-01/O-03 in build |
| 6 Functional requirements | COMPLETE | `docs/matrices.md` §6 | Annex §5 FR1–FR14 + FR15–FR18; FR19–FR26 | Status DRAFT/OPEN pending tests; LFU requirement confirmed, not implemented |
| 7 Nonfunctional requirements | COMPLETE | `docs/matrices.md` §7 | Annex §6 QR1–QR8 + QR09–QR11 | P-02 targets unmeasured; QR-10 OPEN; QR-11 requirement only |
| 8 Estimates | COMPLETE | `docs/estimates.md` §8.1–8.6 | Arithmetic from labeled assumptions | Replace with measurements Phase 1 |
| 9 Tradeoffs/risks | COMPLETE | `docs/phase0-review.md` §9 | GFG #3 inspected; T-01–T-12 audited, T-13–T-19 decision cards, R1–R11 | Settling evidence is Phase 1+; E8 is Phase 2 |
| 10 Acceptance cases/eval plan | COMPLETE | `docs/matrices.md` §10 + §10A | C1–C25 incl. C24a–C24c, RSC-01–RSC-21, metrics with denominators | Eval not run; planned only |
| 11 Slice vs final scope, ledger | COMPLETE | `docs/phase0-review.md` §11 | Master plan §8/§10, annex §9, LFU concept preview | O-02 course interpretation; E4–E6 OPEN |
| 12 Traceability, decision log | COMPLETE | `docs/matrices.md` §12 + `docs/decisions.md` §2 | Need→FR→case→NFR→check; dated D/P/O log | O-01–O-06 remain open/deferred |
| 13 Review and Phase 1 experiments | COMPLETE | `docs/phase0-review.md` §13 | Contradictions C-1–C-7, E1–E7 plus E8 Phase 2 follow-up, spike ledger | Gate awaits owner review |

**Consistency check (run against artifacts):** journeys J2/J3/J7 match D-01–D-12 and FR-04/06/08/09/11/12/23; acceptance C2/C3/C5/C16 implement D-01; C7/C8/C9/C24a–C24c implement D-04 with exact O-03 visibility DECIDED 21 Dec 2026; unsupported requests remain distinct from insufficient accessible evidence; C10 implements `UNAVAILABLE` with no negative cache; C21/C25 separate matching, pending, and revoked approval; C22/C23 use claim-level statuses and do not treat IC unreachability as `ACCESS_REQUIRED` or `UNAVAILABLE`; the corpus blueprint maps C1–C25 to proposed source IDs without creating records; estimates A1–A5 match corpus/case counts; numeric NFR targets (including appended QR-12–QR-16) and cache TTL/capacity remain provisional/unmeasured, while bounded LFU is confirmed but not implemented. No step has an unresolved blocking contradiction. Open items are explicitly `DEFERRED → Phase 1` or owner-decision items with owners.

**Blocker vs deferred:** no workflow blocker; O-03/P-01 are DECIDED and no longer owner decisions to request. O-01 blocks only the *public live claim*, O-05 only the persistence claim, and O-06 only the model-feasibility claim; none blocks the local slice. O-02/O-04/P-02 are deferred with owners.

### Owner explanations requested before Phase 0 is declared complete
1. **Blue/Green:** Explain C2, C3, C5, and C16 in one minute: which source settles ownership at each time, and why C5/C16 are not Green.
2. **Access:** Explain C7 vs C8 vs C24a–C24c: exact allowed wording for each, which routing metadata may appear, what a no-discover viewer must not see, and which internal distinction is audit-only.
3. **Outage:** Explain C10: correct status, forbidden behavior, why no negative cache entry is created, and how labeled replay differs from a live answer.
4. **Actionability/high-risk (D-09):** Explain C22 (urgent + IC unreachable + documented escalation route + no approval), C23 (same but no route), and C25 (revoked approval): what the engineer may do now, what needs human authorization, exact gap wording behavior, and two forbidden claims.
5. **Request/response contract:** Walk the C22 checkout request from annex §3.5 and corpus blueprint §5: name the claim fields, explain why overall is `NEEDS_REVIEW` while some claims are `ANSWERED`, and state the safe next step.
6. **LFU concept (D-10):** Using the three-slot checkout passage example in corpus blueprint §8.3, explain what FIFO/LRU/LFU would evict, why TTL and invalidation still matter, and why a cache hit still requires authorization.

**Owner decisions requested at the exit:** acknowledge that E4–E6 remain OPEN and that LFU is a later-phase implementation requirement, not an existing artifact. O-03/P-01 visibility is already DECIDED and must not be re-requested.

**Gate rule:** Phase 0 is `AWAITING OWNER REVIEW` until the owner confirms the remaining exit summary; O-03/P-01 was decided 21 Dec 2026. A Phase 1 prototype baseline exists but is not verified/complete.
