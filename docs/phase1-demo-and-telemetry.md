# Phase 1 demo + telemetry (local slice)

## Setup / run (local, no paid service, no DB/queue/LLM)
- Repeatable isolated env (portable): `uv sync --frozen` (uses `pyproject.toml` + `uv.lock`; installs dev deps including `pytest`, `httpx`, `uvicorn`, `ruff`).
- Serve: `uv run uvicorn incident_desk.api:app --host 127.0.0.1 --port 8000`
- Test suite: `uv run python -m pytest -q` (latest local: `49 passed, 1 warning in 7.15s`, 22 Dec 2026)
- Static check: `uv run ruff check src tests` (latest local: `All checks passed!`)
- Minimal CI workflow added: `.github/workflows/ci.yml` (runs same uv/ruff/pytest commands on GitHub Actions; **not executed on GitHub in this workspace**).

## Reproducible browser steps (no screenshot artifact)
1. Open `http://127.0.0.1:8000/`.
2. Leave defaults (`Who owned checkout at the incident time?`, `checkout`, `2026-03-01T02:14:00Z`, `on_call_engineer`, `latest_available`), click **Send fresh /ask request**.
3. Observe outcome `ANSWERED`, ownership claim naming Blue, clickable exact citation `REG-CHECKOUT@v1#owner_row`, request ID, and "How this answer was reached" stages (`interpret`, `access`, `fetch`, `authority_time`, `build`).
4. Change question to `Am I authorized to roll back checkout?`, action time `2026-03-01T03:10:00Z`, incident `INC-104`; click Send. Observe new request ID, "not authorized" claim citing `APR-INC104-ROLLBACK-REV@v1#revocation`, updated diagnostics.
5. Switch demo persona to `public`, ask the ownership question; observe generic insufficient evidence, no citations, redacted diagnostics, and dashboard showing `no_discover_redacted`.
6. Dashboard on the same page (or `GET /metrics?persona=...`) shows request count, outcome/error counts, duration min/p50/p95/max, and recent bounded events with stages. Labeled "since process start"; in-memory bounded only, not persistent or cross-worker.

## Privacy / visibility
- Raw visitor question text and secrets are never logged in structured logs, traces, or metrics; only bounded stage/status/duration and access-permitted synthetic citation details are retained.
- `/metrics` and inline diagnostics honor the same persona visibility policy as `/ask`.
- Structured logs go to stdout (`incident_desk.structured`) with request ID, outcome, HTTP status, duration, and stage/status; capped in-memory telemetry `MAX_EVENTS=200`, `MAX_RECENT=50`.
- Demo persona is a labeled simulation (not authentication); incident context is user-supplied/selected (not authenticated); no action endpoint.
