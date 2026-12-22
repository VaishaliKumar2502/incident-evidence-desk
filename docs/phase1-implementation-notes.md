# Phase 1 implementation notes (small slice)

## Scope implemented
- Small typed domain core in `src/incident_desk/` (`domain.py`, fixtures, access, resolvers, router, API).
- Fictional versioned evidence fixtures only (no external DB/queue/embeddings/LLM).
- `/ask` FastAPI endpoint + `/health` (process health only).
- Evidence citations resolve to exact in-fixture spans (`source_id`, `version_id`, `span_id`).

## Evidence included
- Ownership registry: checkout Blue v1 `[2026-01-01T00:00:00Z, 2026-03-01T03:00:00Z)`, Green v2 `[2026-03-01T03:00:00Z, null)`.
- Inventory correction (separate): Amber v1 recorded 01:00Z effective same interval; Violet v2 recorded 04:00Z supersedes/corrects v1.
- Alerts: checkout alert evidence (observed symptom) with timestamps/coverage.
- Runbook: narrow checkout-timeout runbook v3 with diagnostics + rollback-guard span (procedure only, no approval).
- Approvals: INC-104 rollback grant v1 (valid 02:45Z-03:00Z) and signed revocation v1 effective 02:55Z.

## Rules enforced
- Recorded/known time (`recorded_at` / `as_known_at`) distinct from effective/incident/action time.
- Ownership uses only signed+approved valid intervals; active overlap without valid supersession => `NEEDS_REVIEW`.
- Approval: matching signed revocation => not authorized (cited). No matching accessible grant => cannot establish authorization (not denial). Runbook never grants permission.
- Discover/read/no-discover persona filtering before claim construction; no-discover returns generic insufficient evidence with no record IDs/metadata leak.
- Unsupported action execution (e.g. restart) declined as read-only/unsupported.
- Missing context returns clarification (no guessing).

## Extension point (small)
- `InMemorySourceAdapter` + resolver functions accept record lists; adding a new versioned registry source requires no resolver logic change (`test_typed_adapter_extension_without_changing_resolver`).
- `router.QUESTION_ROUTE_EXTENSIONS` and `router.RESOLVER_EXTENSIONS` allow a named question route/resolver extension without editing unrelated logic (`test_qr12_maintainability_extension_question_route_and_source_adapter`).

## Local setup/test command
Repeatable isolated env (repo-local, no system Python):
- `uv sync --python /Users/vaishaligupta/.local/share/uv/python/cpython-3.11-macos-aarch64-none/bin/python3.11` with `[dependency-groups] dev`
- `.venv/bin/python -m pytest -q` (`49 passed, 1 warning in 7.22s`)
- `.venv/bin/ruff check src tests` (`All checks passed!`; project `[tool.ruff.lint] select = ["E4","E7","E9","F"]`; CI **NOT CONFIGURED**)

## Known gaps / risks
- Interpreter is deterministic/keyword-based (small supported set only); ambiguous natural language may be unsupported/clarified.
- No persistent store, no auth, no real deployment, no model/RAG, no watermark/index pipeline.
- API schema is a minimal Phase 1 slice, not final contract.
- Legacy prototype test (`tests/legacy_prototype_test_main.py.old`) kept but not runnable against new package API.
- Starlette TestClient deprecation warning observed (httpx/TestClient compatibility warning).
