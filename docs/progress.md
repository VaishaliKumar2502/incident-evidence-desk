# Progress record

**Project:** Incident Evidence Desk — zero-cost synthetic portfolio demo.
**Current phase:** Phase 0 artifacts reconciled; Phase 1 local implementation/verification PASSED; E4/E5/E6 public-path, persistence, and optional-inference eligibility BLOCKED; awaiting owner review.
**Updated:** 22 Dec 2026 (Phase 1 local checks 49 passed, ruff clean, provider/public-route ledger in `estimates.md §8.9`; no commit/push/deploy).

## Phase 0 status

| Step | Status | Artifact / section | Verified evidence | Next action |
| --- | --- | --- | --- | --- |
| 1 Problem/scope | COMPLETE | `phase0-review.md` §1 | Source docs + D-01–D-12 | Owner review |
| 2 Stakeholders/journeys | COMPLETE | `matrices.md` §2 | Annex J1–J4, extended J5–J7 | O-03/P-01 visibility DECIDED 21 Dec 2026 |
| 3 Scenarios | COMPLETE | `matrices.md` §3 | N/B/X/M/A/K/I/O catalogue incl. P4/A5 | Owner review |
| 4 Boundary/sources | COMPLETE | `matrices.md` §4, `corpus-blueprint.md` | Master §4/§7, annex §7, planned source IDs, DATA/CACHE boundaries, D-10 correctness | Apply decided O-03 metadata in code/tests |
| 5 Business rules | COMPLETE | `decisions.md` §2/§5, annex §3.5 | D-01–D-12, claim roll-up, decided visibility, cache correctness | Apply decided P-01/O-03 in code/tests |
| 6 FR | COMPLETE | `matrices.md` §6 | FR-01–FR-26 | Test in Phase 1; LFU requirement NOT implemented |
| 7 NFR | COMPLETE | `matrices.md` §7 | QR-01–QR-16 | Baseline P-02 targets; new QR-12–QR-16 DRAFT/OPEN, no results claimed; QR-10 OPEN; QR-11 requirement only |
| 8 Estimates | COMPLETE | `estimates.md` §8 | Labeled arithmetic | Replace with measurements |
| 9 Tradeoffs/risks | COMPLETE | `phase0-review.md` §9 | GFG #3, T-01–T-12 audited, T-13–T-19 cards, R1–R11 | Phase 1+ evidence; E8 decides ingestion cadence in Phase 2 |
| 10 Acceptance/eval | COMPLETE | `matrices.md` §10/§10A, `corpus-blueprint.md` §6 | C1–C25 incl. C24a–C24c, RSC-01–RSC-21, record-to-case map, metric denominators | Run experiments E1–E7; E8 is Phase 2 follow-up |
| 11 Slice/scope/ledger | COMPLETE | `phase0-review.md` §11 | Master §8/§10, annex §9, LFU concept preview, phased tradeoff teaching order | O-02; E4–E6 OPEN |
| 12 Traceability/decisions | COMPLETE | `matrices.md` §12, `decisions.md` §2 | Need→FR→case→NFR→check, D/P/O log | O-01–O-06 |
| 13 Review/experiments | COMPLETE | `phase0-review.md` §13–§14 | C-1–C-7, E1–E7 plus E8 Phase 2 follow-up, spike ledger | **Owner exit review** |

**Phase 0 gate:** `AWAITING OWNER REVIEW` — data/evidence audit, request/response contract, fixture splits, D-10/D-11/D-12, and corpus refinement are drafted; not complete until owner explains Blue/Green, access, outage, high-risk actionability/escalation, the C22 request/response walkthrough, and LFU concept, confirms the exit summary. O-03/P-01 visibility is already DECIDED and must not be re-requested.

**Phase 1 status (honest):** implemented Phase 1 slice in `src/incident_desk/` with `49 passed, 1 warning` in isolated `.venv` and `.venv/bin/ruff check src tests` = `All checks passed!`; E1/E2/E3 local PASS, E7 exact-citation `8/8` and lexical candidate aid `recall@3=4/8` (not a successful general retriever). Local Uvicorn 5.0 s window and local process peak RSS recorded in `estimates.md §8.8`. **Public demo / E4 / E5 hosted / E6 real account eligibility remain BLOCKED / UNVERIFIED**; see `estimates.md §8.9`. Phase 1 is **NOT** marked complete while the agreed public target and mandatory E4/E5/E6 acceptance remain unverified. CI **NOT CONFIGURED**.

## Phase gates (Phase 1 local pass; Phase 2+ planned)

| Phase | Goal | Gate | Status |
| --- | --- | --- | --- |
| 1 | Baseline design + zero-cost feasibility | Local slice tests/checks pass; E4/E5/E6 spike records contain evidence or honest blockers; public target must not be marked complete without real public evidence | LOCAL ACCEPTED (`49 passed, 1 warning`; `ruff All checks passed!`; CI workflow added, not executed on GitHub) / PUBLIC BLOCKED (E4/E5 hosted/E6 real account eligibility unverified; honest blockers in `estimates.md §8.9`) |
| 2 | Ingestion + versioned corpus; teach T-15–T-18 one at a time | No stale version or older derived watermark appears current; Green/revocation cannot be overridden by a stale projection | NOT STARTED |
| 3 | Retrieval + ablation; revisit storage/projection tradeoffs with evidence | Same-case measured vector/graph/hybrid/rerank comparison; every result traces to a permitted authoritative span | NOT STARTED |
| 4 | Reasoning + reconciliation | Conflict/future/access/failure/stale-derived cases return correct claim status | NOT STARTED |
| 5 | Workflow/API + bounded tools; teach fail-closed availability | Timeouts, stale watermarks and tool failures never fabricate a source or serve stale authority | NOT STARTED |
| 6 | UI + evidence workspace | New visitor completes four cases unaided | NOT STARTED |
| 7 | Eval/QA hardening | Named runs, failures, denominators, human review | PARTIAL: E1/E2/E3/E7 local named runs in estimates §8.8; larger human review NOT STARTED |
| 8 | Reliability + LFU; revisit T-19 with cache | Uncached baseline first; bounded LFU parity tests pass; newer authority wins over old cache/view | NOT STARTED; uncached baseline measured in estimates §8.8 |
| 9 | Publish + rehearsal | Fresh public visitor reproduces claims; all links work | NOT STARTED |

## Decision ledger shortcuts

Confirmed: D-01 canonical Blue registry, D-02 intervals/atomic transfer/overlap, D-03 provenance vs approval vs correctness, D-04 discovery/read split and wording, D-05 read-only/dependency, D-06 live target + replay fallback, D-07 zero cost, D-08 13-step Phase 0, D-09 actionable brief + no invented escalation/exception + urgency no bypass, D-10 bounded LFU requirement in Phase 8 with cache correctness and no early implementation claim, D-11 Phase 1 public-path/persistence/model-feasibility spikes, D-12 authoritative vs derived boundary with watermark gating and fail-closed claims.
Decided: O-03/P-01 minimal discover-only disclosure (record kind, known/allowed service association, permitted access-request route; no version/window/title/content/approval result; no-discover silence). Proposed: P-02 provisional NFR targets.
Open/deferred: O-01 public live path, O-02 course interpretation, O-04 coding-model charges, O-05 persistence/restart behavior, O-06 model feasibility/quota/exhaustion.

## Next step

1. Owner review of `estimates.md §8.8–§8.9` and this progress record; do **not** re-request O-03/P-01 visibility (DECIDED).
2. Owner pushes the existing repo/branch to GitHub (manual, no assistant commit/push) and confirms GitHub renders `docs/diagrams/*.mmd`.
3. Owner/manual E4/E6 verification only if account permits and no payment method/paid plan is required: deploy no-charge Python FastAPI public path, verify stranger fresh `POST /ask`, evidence display, dashboard, idle wake-up, and fixture/telemetry restart behavior; report real URL only after a real request. Optional inference remains deferred unless actual account eligibility and limits are verified.
4. Exact next slice after review (not started): `E4/E5/E6 public-route, persistence, and optional-inference eligibility verification on the small immutable Phase 1 fixture slice`. Full corpus, general ingestion, vector/graph retrieval, polished incident dashboard, and bounded LFU remain later phases.

## Change log

- 20 Dec 2026 — Created `README.md`, `docs/decisions.md`, `docs/matrices.md`, `docs/estimates.md`, `docs/phase0-review.md`, `docs/progress.md`. Original master plan, annex, PDFs, prompt, and README_START_HERE.md left unchanged. No code or tests created; no commands beyond directory creation and file writes performed.
- 20 Dec 2026 — Updated master plan §1/§3/§4 and annex §1/§3/§4/§5 for actionable brief (D-09): observed impact, upstream investigation leads, downstream potential impact, owner-at-T vs current contact, permitted diagnostics, unresolved questions, human approval/escalation rules. Added D-09, FR-15–FR-18 (annex), FR-19–FR-22 (matrices), cases C17–C24, risk matrix RSC-01–RSC-20 (high-risk C22/C23). No second source of truth; no live telemetry claimed. Phase 0 remains AWAITING OWNER REVIEW (4 exit prompts).
- 20 Dec 2026 — Completed the focused data/evidence audit against current docs and the course scenario. Created `docs/corpus-blueprint.md` with planned source inventory, source-to-answer map, logical data contract, worked C22 case, C1–C24 record map, corpus validation check, and explicit DATA/CACHE phase boundaries. Reconciled claim-level statuses for C22/C23/C24, replaced stale C-1 wording, proposed minimal O-03 metadata, removed final-LFU wording from estimates, and linked the blueprint from source docs. No source files, indexes, cache, code, tests, or measurements created.
- 20 Dec 2026 — Completed the Part A/A2/B contract, fixture, LFU, and spike reconciliation without restarting Phase 0. Added D-10 (bounded LFU in Phase 8 with correctness requirements; no implementation claim) and D-11 (Phase 1 public-path, persistence, and model-feasibility spikes); added annex §3.5 request/response contract; split C24 into C24a–C24c and added C25 revoked approval; clarified C16 and C21; added FR-23–FR-26, QR-11, exact D-04 visibility proposal, LFU teaching note, Phase 1 spike ledger, and C22 request/response walkthrough. Updated master plan v2.3, matrices, corpus blueprint, phase0 review, estimates, and progress. No code, cache, corpus files, tests, live deployment, or measured result created.
- 20 Dec 2026 — Audited T-01–T-12 for storage shape, ingestion cadence, consistency boundary, record shape, and correctness-vs-availability coverage; found zero fully covered, three partial, two absent. Expanded the same register with T-15–T-19 project-specific cards and a consistency-boundary rule: authoritative registry/approval/roster/permission state vs derived keyword/vector/graph/cache views, gated by source versions/watermarks. Corrected T-04 so "no answer cache" and the 60 s freshness target are not described as strong consistency. Added phased one-at-a-time teaching order and E8 Phase 2 ingestion experiment; updated master plan §10 and progress phase gates. No database, streaming platform, distributed infrastructure, code, or measured result created.
- 21 Dec 2026 — Preserved existing prototype, initialized Git safely (`.gitignore` added for caches/venvs/secrets), and created baseline commit `fa3ecbb` before edits. Reconciled docs with Phase 1 decisions: confirmed 2026-03-01 UTC Blue/Green checkout fixture, D-04 disclosure levels, signed revocation as cited proof, unsupported-vs-missing split, provisional watermark (no implementation claim), separate inventory correction example, small runbook path with "restart service" classified as state-changing, free-text/optional context, and honest Phase 1 status. Updated `README.md`, `docs/decisions.md`, `docs/progress.md`, `docs/architecture.md`; preserved master/annex/phase0 artifacts as historical context (not silently rewritten). No tests run (pytest missing in inspected env), no push/deploy.

## Phase 1 slice completion (22 Dec 2026)

- VERIFIED locally (latest): `.venv/bin/python -m pytest -q` = `49 passed, 1 warning in 7.22s`; `.venv/bin/ruff check src tests` = `All checks passed!` with project `[tool.ruff.lint] select = ["E4","E7","E9","F"]`; isolated setup `uv sync --python /Users/vaishaligupta/.local/share/uv/python/cpython-3.11-macos-aarch64-none/bin/python3.11` with `[dependency-groups] dev`. Warning is Starlette `httpx` deprecation in `.venv/lib/python3.11/site-packages/fastapi/testclient.py:1`. Earlier E2/E3 pass: `43 passed, 1 warning in 0.29s` via `uv run --python ... --with pytest --with fastapi --with httpx python -m pytest -q`. No commit/push performed.
- E2 nonleakage fixed: persona-scoped `TelemetryStore`, safe citation click DOM rendering/listeners, untrusted punctuation/markup exact-span test; E3 controlled API seam `api._source_lookup` verified via real HTTP `503` with exactly one metric event and correlated `request_id` log/trace (no manual telemetry insert).
- Prompt 5 artifacts: editable Mermaid `.mmd` + locally rendered `.svg` in `docs/diagrams/`, E7 named 8-case lexical baseline (`docs/phase1-e7-case-set.json`, `src/incident_desk/lexical_baseline.py`), local measurement/estimation ledger in `docs/estimates.md §8.8`, decisions D-13–D-16 in `docs/decisions.md §5.12`, architecture update in `docs/architecture.md`.
- Latest local spikes/tests (`tests/test_phase1_spikes_qr.py`): E5 local repeat-process fixture persistence PASS with volatile telemetry limitation; E6 simulated `429` quota exhaustion via `api._inference_seam` / `QuotaExhaustedError` PASS (no paid fallback/silent replay); QR-12 route/resolver extension PASS; QR-14 actual child process peak RSS `54,509,568 bytes` / `51.98 MiB` after 200 `/ask`; QR-15 security boundary PASS; QR-13 local Uvicorn named 5.0 s window `10/10` `/health` `200`, `0` errors, cold `/ask` `10.74 ms`, warm `[10.0, 6.37, 5.36, 5.17, 5.78] ms` (local only, not public).
- CORRECTED LABELS: `628.3 req/s` = local in-process `TestClient` threads, not hosted capacity; `386.5 KB` = `tracemalloc` allocations during measured loop, not total process RAM; E7 lexical `recall@3=4/8` = small candidate aid, not a successful general retriever; `≤3 s` warm p95 and `≤60 s` source freshness remain `provisional`; no source-change freshness claimed from immutable packaged fixtures; no uptime SLO extrapolated.
- BLOCKED / UNVERIFIED: GitHub Mermaid rendering until push; public route/E4, hosted E5 restart, real E6 account eligibility, hosted latency/RAM, larger corpus recall, and multi-worker concurrency. CI **NOT CONFIGURED**. Provider terms/costs/exposure/retention/NFR ledger and exact manual user steps recorded in `estimates.md §8.9`. **Exact next slice (not started):** `E4/E5/E6 public-route, persistence, and optional-inference eligibility verification on the small immutable Phase 1 fixture slice`; full corpus, general ingestion, vector/graph retrieval, polished incident dashboard, and bounded LFU remain later phases. Stop for owner review; do not start Phase 2.

## Phase 2 reconciliation / Phase 1 foundation slice (23 Dec 2026, local)

- `git status --short --branch` before slice: `## main...origin/main` (clean).
- Implemented in this slice (local): created `docs/phase2-ingestion-review.md`; updated `docs/decisions.md`, `docs/progress.md`, `README.md`; fixed unknown-persona fail-closed access; required explicit synthetic `signature_valid==True`; made citation hydration use the same resolved record set as the answer; made mixed/brief responses incomplete when required parts are missing; added Team-name fixture values/display text while preserving stable citation IDs and temporal facts.
- Tests/gates run: `.venv/bin/python -m pytest -q` => `58 passed, 1 warning in 6.72s` (Starlette/httpx deprecation warning from testclient dependency). `.venv/bin/ruff check src tests` => `All checks passed!`.
- Still planned (not implemented): `data/corpus/base/*` original files, `data/corpus/variants/*`, `data/corpus/manifest.json`, `eval/` labeled cases, ingestion CLI, PostgreSQL schema/migrations, atomic publish/query-by-revision runtime, derived watermark/E8 enforcement, real Vercel deployment, and provider/hosted eligibility evidence.
- Hosted gates remain unverified: Vercel public deploy, free-account eligibility, PostgreSQL hosting eligibility/persistence/cold start, and E4/E5/E6 real evidence.
