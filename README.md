# Incident Evidence Desk — navigation

This is a navigation page only. It is **not** a product specification.

## Source documents (do not edit to resolve conflicts)

| Document | Role |
| --- | --- |
| [Incident_Evidence_Desk_Master_Plan.md](Incident_Evidence_Desk_Master_Plan.md) | Current product source of truth (root, v2.4, 20 Dec 2026) |
| [Incident_Evidence_Desk_Requirements_v0.md](Incident_Evidence_Desk_Requirements_v0.md) | Requirements annex; defers to the master plan |
| [GenAI_M14_Capstone_Scenario.pdf](GenAI_M14_Capstone_Scenario.pdf) | Original Module 14 course obligations (separate ledger) |
| [GenAI_Capstone_AI_Coding_Assistant_Playbook.pdf](GenAI_Capstone_AI_Coding_Assistant_Playbook.pdf) | Suggested workflow; not a second product spec |
| [OpenCode_Project_Mentor_Prompt.md](OpenCode_Project_Mentor_Prompt.md) | Working agreement and phase route |
| [README_START_HERE.md](README_START_HERE.md) | Original handoff note |

Later explicit owner decisions supersede product proposals in the source documents. Course obligations are preserved separately. See [`docs/decisions.md`](docs/decisions.md) for the dated hierarchy and exact supersession locations.

## Phase 0 discovery artifacts

| Artifact | Contents |
| --- | --- |
| [`docs/phase0-review.md`](docs/phase0-review.md) | Step 1 problem/scope, Step 9 T-01–T-12 audit + T-15–T-19 decision cards, Step 11 phase teaching order, Step 13 review/spike ledger, and exit checkpoint |
| [`docs/matrices.md`](docs/matrices.md) | Steps 2–4, 6–7, 10, 12: journeys J1–J7, scenarios, source inventory, FR-01–FR-26, QR-01–QR-11, C1–C25, traceability |
| [`docs/corpus-blueprint.md`](docs/corpus-blueprint.md) | Proposed corpus layout, source-to-answer map, data contract, worked C22 request/response, C1–C25 record map, DATA/CACHE boundaries, LFU teaching note |
| [`docs/decisions.md`](docs/decisions.md) | Step 5 business rules, exact visibility proposal, cache correctness, authoritative-vs-derived boundary, overall roll-up, and Step 12 dated D-01–D-12 log |
| [`docs/estimates.md`](docs/estimates.md) | Step 8 arithmetic, assumptions, deferred LFU comparison, and Phase 1 spike obligations |
| [`docs/progress.md`](docs/progress.md) | Per-step status, phase gate status, three OPEN Phase 1 spikes, next step, and change log |

## Conventions

- **Statuses:** `COMPLETE`, `DRAFT`, `MISSING`; blockers are labeled `BLOCKER`, deferred items `DEFERRED → Phase 1`.
- **Estimates are not measurements.** No test result, metric, quota, price, or deployment is claimed as verified unless a reproducible run artifact is linked.
- **Requirements are not implementations.** Bounded LFU is a confirmed Phase 8 requirement (D-10), but no cache exists; Phase 1 public-path, persistence, and model-feasibility findings remain OPEN (D-11).
- **Tradeoffs are provisional.** No database, streaming platform, or distributed infrastructure is selected solely to demonstrate vocabulary; derived views are gated by authoritative versions/watermarks.
- **Learning map:** Jam with AI, https://jamwithai.substack.com/p/system-design-for-engineers-all-concepts (guide, not spec). Phase 0 uses Part I (#1–#4); inspected articles are listed in `docs/phase0-review.md`.
