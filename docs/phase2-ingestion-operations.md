# Phase 2 ingestion operations

This is a synthetic, local operator workflow. It does not expose a public upload or publish API. With `INCIDENT_DESK_DATABASE_URL` set, `/ask` reads the published PostgreSQL revision; without it, local development still uses the Phase 1 fixture adapter. Hosted mode fails closed if the database URL is missing. See `docs/phase2-runtime-review.md` for the verified scope and open exit checks.

## Set up a local PostgreSQL database

Create a disposable database with a PostgreSQL user that can create tables. Set `INCIDENT_DESK_DATABASE_URL` in your shell to its connection string; keep credentials out of Git. Install the project dependencies with `uv sync --all-groups`, then run:

```sh
uv run python scripts/check_corpus_manifest.py
uv run python scripts/check_phase2_eval.py
uv run python scripts/phase2_ingest.py migrate
uv run python scripts/phase2_ingest.py validate data/corpus/base/registry/checkout_ownership_v1.csv
uv run python scripts/phase2_ingest.py publish --bundle base --scenario canonical_base
uv run python scripts/phase2_ingest.py status
```

`validate` checks the manifest hash and parses without DB writes. `publish --bundle base` imports the complete base bundle in one transaction and advances the published revision pointer; all accepted base versions, including historical `REG-CHECKOUT@v1` alongside `REG-CHECKOUT@v2`, remain revision members so event-time/as-known-at queries can resolve the ownership timeline. A rejected file aborts that bundle. A protected quarantine attempt is recorded separately. `publish --source-path PATH` carries accepted members forward, including historical versions with nonoverlapping intervals. Use `correct` or `withdraw` to explicitly retire invalidated versions. `import PATH` records an accepted candidate without publication unless `--publish` is specified. Use `correct` or `withdraw` for the deliberate version replacement and removal workflows; a newer published revision is created and earlier revision membership remains auditable. The synthetic timestamps in the manifest model when fictional incident facts became known; database ingest and publish timestamps describe when this local job actually ran. Do not present the modeled timestamps as measured ingestion latency.

The parser supports the committed text-extractable PDF layout. It does not perform OCR or general PDF decoding. An unsupported PDF or mismatched hash must fail validation and stay out of the published revision. The synthetic `signed` and `signature_valid` fields are explicit test data, not cryptographic proof.

## Run integration tests without touching application data

Set `INCIDENT_DESK_TEST_DATABASE_URL` to a **disposable PostgreSQL test database**, then run `uv run pytest -q tests/test_phase2_postgres_ingestion.py`. Tests create and drop only a generated `ied_test_*` schema in that database. They ignore `INCIDENT_DESK_DATABASE_URL` and `DATABASE_URL`. If no test URL is set, the tests start a disposable local server only when `initdb`, `pg_ctl`, and `postgres` are on `PATH`; otherwise they skip. CI provides a PostgreSQL service and runs these tests. Check that the integration tests actually run rather than reporting skips before claiming database verification.

If a publish fails, inspect the quarantine report and keep the prior published revision. Fix the original input under a new immutable source/version ID, update the manifest hash, validate again, then publish. Do not edit bytes under an already imported identity. To revert an unwanted visible revision, an operator should republish a reviewed set of accepted members; a pointer-revert command and public role checks are still pending.

## Phase 2 exit work still open

- Verify the revised `/ask` path against PostgreSQL with the two-process and historical-transfer tests, then audit whether the cited passage actually supports each claim.
- Gate every derived index on the corresponding published revision watermark once a derived index is built, especially after corrections and approval revocations.
- Run two-process PostgreSQL parity, source-to-answer freshness/visibility measurement, hosted persistence, and public deployment checks. Keep hosted claims labeled unverified until observed.
