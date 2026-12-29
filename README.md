# Incident Evidence Desk — navigation

This is a navigation page only. It is **not** a product specification.

## Source documents (edited only for version/status alignment; no wholesale replacement)

| Document | Role |
| --- | --- |
| [Incident_Evidence_Desk_Master_Plan.md](Incident_Evidence_Desk_Master_Plan.md) | Current product source of truth (root, v2.4, 20 Dec 2026) |
| [Incident_Evidence_Desk_Requirements_v0.md](Incident_Evidence_Desk_Requirements_v0.md) | Requirements annex; defers to the master plan |
| [GenAI_M14_Capstone_Scenario.pdf](GenAI_M14_Capstone_Scenario.pdf) | Original Module 14 course obligations (separate ledger) |
| [GenAI_Capstone_AI_Coding_Assistant_Playbook.pdf](GenAI_Capstone_AI_Coding_Assistant_Playbook.pdf) | Suggested workflow; not a second product spec |
| [OpenCode_Project_Mentor_Prompt.md](OpenCode_Project_Mentor_Prompt.md) | Working agreement and phase route |
| [README_START_HERE.md](README_START_HERE.md) | Original handoff note |

Later explicit owner decisions supersede product proposals in the source documents. Course obligations are preserved separately. See [`docs/decisions.md`](docs/decisions.md) for the dated hierarchy and exact supersession locations.

## Phase 0 / Phase 1 design artifacts

| Artifact | Contents |
| --- | --- |
| [`docs/phase0-review.md`](docs/phase0-review.md) | Step 1 problem/scope, Step 9 T-01–T-12 audit + T-15–T-19 decision cards, Step 11 phase teaching order, Step 13 review/spike ledger, and exit checkpoint |
| [`docs/matrices.md`](docs/matrices.md) | Steps 2–4, 6–7, 10, 12: journeys J1–J7, scenarios, source inventory, FR-01–FR-26, QR-01–QR-16, C1–C25, traceability |
| [`docs/corpus-blueprint.md`](docs/corpus-blueprint.md) | Proposed corpus layout, source-to-answer map, data contract, worked C22 request/response, C1–C25 record map, DATA/CACHE boundaries, LFU teaching note |
| [`docs/phase2-ingestion-review.md`](docs/phase2-ingestion-review.md) | Phase 2 reconciliation plan: corpus/manifest/eval layout, time semantics, Vercel/PostgreSQL choice, controlled ingestion, freshness measurement, and unverified hosted gates |
| [`docs/phase2-exit-matrix.md`](docs/phase2-exit-matrix.md) | Requirement-to-test-to-observed-result matrix, including open PostgreSQL, Preview and Production gates |
| [`docs/phase2-closeout.md`](docs/phase2-closeout.md) | Consolidated Phase 2 closeout (29 Dec 2026): scope traceability, migrations `0001`–`0006`, reader grants/RLS, env var names, API/conversation contracts, per-claim citations, rollback/ownership clarification rules, fresh local test/eval metrics, deployment runbook, manual checklist, and categorized acceptance table |
| [`docs/phase2-public-demo-runbook.md`](docs/phase2-public-demo-runbook.md) | Preview/Production preparation runbook, separate admin vs reader credentials, and manual browser acceptance checklist |
| [`docs/decisions.md`](docs/decisions.md) | Step 5 business rules, owner-decided O-03/P-01 visibility, cache correctness, authoritative-vs-derived boundary, overall roll-up, and Step 12 dated D-01–D-12 log |
| [`docs/estimates.md`](docs/estimates.md) | Step 8 arithmetic, assumptions, deferred LFU comparison, and Phase 1 spike obligations |
| [`docs/phase1-design-decisions.md`](docs/phase1-design-decisions.md) | Phase 1 design record (21 Dec 2026; fictional incident 2026-03-01 UTC): routing, `/ask` contract proposal, authority/time rules, access, observability, acceptance dataset; marks OPEN/RECOMMENDED items |
| [`docs/progress.md`](docs/progress.md) | Per-step status, phase gate status, OPEN Phase 1 spikes, reconciliation notes, next step, and change log |
| [`docs/architecture.md`](docs/architecture.md) | Phase 1 draft architecture (proposed/implemented labels; no unverified implementation claims) |

## Phase 2 repository layout (ingestion slice)

- `data/corpus/base/` — committed original synthetic source files (CSV ownership export, text-extractable PDF runbook, Markdown/TXT notes/procedure material, structured alert/approval/revocation/roster/dependency exports).
- `data/corpus/variants/` — isolated malformed/conflicting/missing/restricted/late/corrected/withdrawn/malicious scenarios.
- `data/corpus/manifest.json` — reproducible manifest with stable IDs, versions, relative paths, SHA-256 hashes, parser/source kind.
- `eval/` — labeled evaluation cases with expected/forbidden claims and citation IDs.
- `src/incident_desk/fixtures.py` — **transitional Phase 1 test/demo adapter only**; not the original corpus and not parser-dependent.

The original synthetic files, manifest, 53 evaluation cases, PostgreSQL migrations `0001`–`0006` (including `0004_demo_conversations.sql` and `0006_conversation_diagnostics.sql`), and controlled ingestion CLI are in the repository. See [`docs/phase2-ingestion-operations.md`](docs/phase2-ingestion-operations.md) for local commands and safety boundaries. When a database URL is configured, `/ask` reads one published PostgreSQL revision and hydrates citations from its permitted source spans; `/conversations` persists simulated-persona conversation turns scoped by an anonymous browser session token. Local development without a database URL can still use Phase 1 fixtures. The current Production gate has not passed; see the exit matrix. Derived-index watermark checks belong after a serving index exists.

Vercel is the chosen public FastAPI demo host; Supabase PostgreSQL is the selected hosted database provider. The public page may load before the database-backed `/ask` path is configured and verified. Supabase Free may pause after inactivity; hosted persistence, quotas, and cold-start behavior are unverified. Synthetic `signature_valid` flags are demo metadata, not cryptographic verification. Demo personas are simulated roles over synthetic data, not authentication.

## Conventions

- **Statuses:** `COMPLETE`, `DRAFT`, `MISSING`; blockers are labeled `BLOCKER`, deferred items `DEFERRED → Phase 1`.
- **Estimates are not measurements.** §8.1–§8.7 in `docs/estimates.md` are arithmetic assumptions (20 Dec 2026). §8.8–§8.9 contain 22 Dec 2026 local measured results and honest blockers; public-path, hosted persistence, and real provider-quota evidence remain unverified.
- **Requirements are not implementations.** Bounded LFU is a confirmed Phase 8 requirement (D-10), but no cache exists. The local Phase 2 closeout tree (uncommitted on `phase2-supabase-preview@c39b749` as of 29 Dec 2026; see [`docs/phase2-closeout.md`](docs/phase2-closeout.md)) passes tests/static checks on disposable local PostgreSQL (`168 passed, 1 warning`, including 53/53 DB eval outcomes and conversation RLS/security tests; `ruff All checks passed!`). Real-browser Playwright checks (module not installed), remote `0006` application, authenticated Preview UI verification (Preview URL returns HTTP 302 Vercel SSO), and Production `published_postgres_revision` evidence mode (last recorded 25 Dec was `fixture`) remain UNVERIFIED/OPEN.
- **Tradeoffs are provisional.** No database, streaming platform, or distributed infrastructure is selected solely to demonstrate vocabulary; derived views are gated by authoritative versions/watermarks.
- **Request outcomes:** understood-but-unsupported/unimplemented or action-execution requests are distinct from supported claims with insufficient accessible evidence. Keep outcome/status labels separate.
- **Runbook safety (Phase 1):** runbook text is procedure guidance only, not incident/action approval. "Restart service" is classified as a **state-changing** step and must never be presented as permitted-now without a separately documented policy and recorded approval (D-03/D-09; Phase 1 design).
- **Learning map:** Jam with AI, https://jamwithai.substack.com/p/system-design-for-engineers-all-concepts (guide, not spec). Phase 0 uses Part I (#1–#4); inspected articles are listed in `docs/phase0-review.md`.
