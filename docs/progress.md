# Progress record

**Project:** Incident Evidence Desk — zero-cost synthetic portfolio demo.
**Current phase:** Phase 0 (Problem discovery and testable requirements).
**Updated:** 20 Dec 2026.

## Phase 0 status

| Step | Status | Artifact / section | Verified evidence | Next action |
| --- | --- | --- | --- | --- |
| 1 Problem/scope | COMPLETE | `phase0-review.md` §1 | Source docs + D-01–D-12 | Owner review |
| 2 Stakeholders/journeys | COMPLETE | `matrices.md` §2 | Annex J1–J4, extended J5–J7 | P-01/O-03 exact visibility decision |
| 3 Scenarios | COMPLETE | `matrices.md` §3 | N/B/X/M/A/K/I/O catalogue incl. P4/A5 | Owner review |
| 4 Boundary/sources | COMPLETE | `matrices.md` §4, `corpus-blueprint.md` | Master §4/§7, annex §7, planned source IDs, DATA/CACHE boundaries, D-10 correctness | O-03 proposed metadata confirmation |
| 5 Business rules | COMPLETE | `decisions.md` §2/§5, annex §3.5 | D-01–D-12, claim roll-up, exact visibility proposal, cache correctness | P-01/O-03 confirmation |
| 6 FR | COMPLETE | `matrices.md` §6 | FR-01–FR-26 | Test in Phase 1; LFU requirement NOT implemented |
| 7 NFR | COMPLETE | `matrices.md` §7 | QR-01–QR-11 | Baseline P-02 targets; QR-10 OPEN; QR-11 requirement only |
| 8 Estimates | COMPLETE | `estimates.md` §8 | Labeled arithmetic | Replace with measurements |
| 9 Tradeoffs/risks | COMPLETE | `phase0-review.md` §9 | GFG #3, T-01–T-12 audited, T-13–T-19 cards, R1–R11 | Phase 1+ evidence; E8 decides ingestion cadence in Phase 2 |
| 10 Acceptance/eval | COMPLETE | `matrices.md` §10/§10A, `corpus-blueprint.md` §6 | C1–C25 incl. C24a–C24c, RSC-01–RSC-21, record-to-case map, metric denominators | Run experiments E1–E7; E8 is Phase 2 follow-up |
| 11 Slice/scope/ledger | COMPLETE | `phase0-review.md` §11 | Master §8/§10, annex §9, LFU concept preview, phased tradeoff teaching order | O-02; E4–E6 OPEN |
| 12 Traceability/decisions | COMPLETE | `matrices.md` §12, `decisions.md` §2 | Need→FR→case→NFR→check, D/P/O log | O-01–O-06 |
| 13 Review/experiments | COMPLETE | `phase0-review.md` §13–§14 | C-1–C-7, E1–E7 plus E8 Phase 2 follow-up, spike ledger | **Owner exit review** |

**Phase 0 gate:** `AWAITING OWNER REVIEW` — data/evidence audit, request/response contract, fixture splits, D-10/D-11/D-12, and corpus refinement are drafted; not complete until owner explains Blue/Green, access, outage, high-risk actionability/escalation, the C22 request/response walkthrough, and LFU concept, confirms the exit summary, and confirms or revises the proposed O-03/P-01 visibility fixture. No Phase 1 work started; E4–E6 remain OPEN.

## Phase gates (planned, none started)

| Phase | Goal | Gate | Status |
| --- | --- | --- | --- |
| 1 | Baseline design + zero-cost feasibility | Slice tests pass; E4/E5/E6 spike records contain evidence or honest blockers | NOT STARTED |
| 2 | Ingestion + versioned corpus; teach T-15–T-18 one at a time | No stale version or older derived watermark appears current; Green/revocation cannot be overridden by a stale projection | NOT STARTED |
| 3 | Retrieval + ablation; revisit storage/projection tradeoffs with evidence | Same-case measured vector/graph/hybrid/rerank comparison; every result traces to a permitted authoritative span | NOT STARTED |
| 4 | Reasoning + reconciliation | Conflict/future/access/failure/stale-derived cases return correct claim status | NOT STARTED |
| 5 | Workflow/API + bounded tools; teach fail-closed availability | Timeouts, stale watermarks and tool failures never fabricate a source or serve stale authority | NOT STARTED |
| 6 | UI + evidence workspace | New visitor completes four cases unaided | NOT STARTED |
| 7 | Eval/QA hardening | Named runs, failures, denominators, human review | NOT STARTED |
| 8 | Reliability + LFU; revisit T-19 with cache | Uncached baseline first; bounded LFU parity tests pass; newer authority wins over old cache/view | NOT STARTED |
| 9 | Publish + rehearsal | Fresh public visitor reproduces claims; all links work | NOT STARTED |

## Decision ledger shortcuts

Confirmed: D-01 canonical Blue registry, D-02 intervals/atomic transfer/overlap, D-03 provenance vs approval vs correctness, D-04 discovery/read split and wording, D-05 read-only/dependency, D-06 live target + replay fallback, D-07 zero cost, D-08 13-step Phase 0, D-09 actionable brief + no invented escalation/exception + urgency no bypass, D-10 bounded LFU requirement in Phase 8 with cache correctness and no early implementation claim, D-11 Phase 1 public-path/persistence/model-feasibility spikes, D-12 authoritative vs derived boundary with watermark gating and fail-closed claims.
Proposed: P-01 exact role fixture, P-02 provisional NFR targets.
Open/deferred: O-01 public live path, O-02 course interpretation, O-03 exact discovery-metadata fixture pending owner confirmation, O-04 coding-model charges, O-05 persistence/restart behavior, O-06 model feasibility/quota/exhaustion.

## Next step

Owner answers the six exit prompts in `docs/phase0-review.md` §14, explains the C22 request/response walkthrough and one record-map case from `docs/corpus-blueprint.md` §5/§6, and confirms or revises the exact O-03/P-01 visibility proposal. If answers pass and no contradiction is found, mark Phase 0 COMPLETE and begin Phase 1 experiments E1–E7, starting with the deterministic `resolve_owner` slice; E4–E6 remain OPEN until evidenced, and E8 decides ingestion cadence in Phase 2 (no stack or live-path claim before feasibility evidence).

## Change log

- 20 Dec 2026 — Created `README.md`, `docs/decisions.md`, `docs/matrices.md`, `docs/estimates.md`, `docs/phase0-review.md`, `docs/progress.md`. Original master plan, annex, PDFs, prompt, and README_START_HERE.md left unchanged. No code or tests created; no commands beyond directory creation and file writes performed.
- 20 Dec 2026 — Updated master plan §1/§3/§4 and annex §1/§3/§4/§5 for actionable brief (D-09): observed impact, upstream investigation leads, downstream potential impact, owner-at-T vs current contact, permitted diagnostics, unresolved questions, human approval/escalation rules. Added D-09, FR-15–FR-18 (annex), FR-19–FR-22 (matrices), cases C17–C24, risk matrix RSC-01–RSC-20 (high-risk C22/C23). No second source of truth; no live telemetry claimed. Phase 0 remains AWAITING OWNER REVIEW (4 exit prompts).
- 20 Dec 2026 — Completed the focused data/evidence audit against current docs and the course scenario. Created `docs/corpus-blueprint.md` with planned source inventory, source-to-answer map, logical data contract, worked C22 case, C1–C24 record map, corpus validation check, and explicit DATA/CACHE phase boundaries. Reconciled claim-level statuses for C22/C23/C24, replaced stale C-1 wording, proposed minimal O-03 metadata, removed final-LFU wording from estimates, and linked the blueprint from source docs. No source files, indexes, cache, code, tests, or measurements created.
- 20 Dec 2026 — Completed the Part A/A2/B contract, fixture, LFU, and spike reconciliation without restarting Phase 0. Added D-10 (bounded LFU in Phase 8 with correctness requirements; no implementation claim) and D-11 (Phase 1 public-path, persistence, and model-feasibility spikes); added annex §3.5 request/response contract; split C24 into C24a–C24c and added C25 revoked approval; clarified C16 and C21; added FR-23–FR-26, QR-11, exact D-04 visibility proposal, LFU teaching note, Phase 1 spike ledger, and C22 request/response walkthrough. Updated master plan v2.3, matrices, corpus blueprint, phase0 review, estimates, and progress. No code, cache, corpus files, tests, live deployment, or measured result created.
- 20 Dec 2026 — Audited T-01–T-12 for storage shape, ingestion cadence, consistency boundary, record shape, and correctness-vs-availability coverage; found zero fully covered, three partial, two absent. Expanded the same register with T-15–T-19 project-specific cards and a consistency-boundary rule: authoritative registry/approval/roster/permission state vs derived keyword/vector/graph/cache views, gated by source versions/watermarks. Corrected T-04 so "no answer cache" and the 60 s freshness target are not described as strong consistency. Added phased one-at-a-time teaching order and E8 Phase 2 ingestion experiment; updated master plan §10 and progress phase gates. No database, streaming platform, distributed infrastructure, code, or measured result created.
