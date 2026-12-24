# Phase 2 runtime review — 24 Dec 2026

## Observed baseline

The pushed Prompt 5 attempt at `7be8c2b` connects `/ask` to published PostgreSQL data when `INCIDENT_DESK_DATABASE_URL` is set. The user's Mac ran `tests/test_phase2_db_ask_eval.py -s` against local PostgreSQL: 51/51 labeled outcomes, 56/56 expected claim/status/text checks, 54/54 required citations, zero forbidden citations, zero reported access leaks. That is a successful check of the authored dataset, not evidence that arbitrary free-text questions are supported. The GitHub Actions run for that commit failed at an unused import before PostgreSQL tests ran.

## Local continuation in this patch

- The `/ask` database request reads one repeatable-read, read-only transaction. Revision pointer, permission events, typed facts, and citation spans share a database snapshot.
- A hosted request without `INCIDENT_DESK_DATABASE_URL` returns `UNAVAILABLE` rather than silently serving Phase 1 fixtures. Local fixture mode remains available for Phase 1 development.
- If even one relevant authority record is unreadable, the resolver does not establish the answer from its readable siblings; discoverable records produce `ACCESS_REQUIRED`, undiscoverable records yield a generic insufficient-evidence result. Public traces omit aggregate source counts.
- Both base-bundle and single-source publication keep accepted historical transfer intervals. Explicit correction and withdrawal retire invalidated versions. A conflicting current roster contact needs human review instead of a last-write choice.
- Database-mode logs label supported simulated personas accurately. Vercel's FastAPI module entrypoint is set in `pyproject.toml` but no Vercel build or deployment has been run.
- New tests cover the safety decisions and a two-process before/after published transfer. PostgreSQL integration tests in this patch remain **unverified in this workspace**, which has no server binaries. Run the full suite with local PostgreSQL before claiming the gate passes.

## Open Phase 2 exit checks

1. Run the new two-process and historical-transfer PostgreSQL tests, then rerun all gold cases. Inspect any failures rather than changing labels to fit output.
2. Verify claim support against actual cited text, not just citation identity and permission. Audit held-out phrasing beyond the current phrase-specific router. A valid citation can fail to support a claim.
3. Measure a controlled accepted update: source recorded/received -> ingested -> published -> first observed answer using that revision. The fictional March timestamps are not real deployment latency. The current direct typed-record path has no derived retrieval index; watermark/rebuild tests require an actual derived index before the E8 stale-index gate can be claimed.
4. Verify a public Vercel path with a persistent PostgreSQL account, restart/persistence, concurrency/connection bounds, cost limits, and role-safe citations. No hosted result is claimed here.

## Phase 3 design checkpoint (decisions still open)

The master plan calls Phase 3 **Retrieval**: compare structured/lexical baseline with source-backed vector and dependency-graph candidates; each candidate is a derived view of a published revision, never authority for ownership or approval. Use the 51 labeled cases plus newly authored paraphrase and multi-document cases. Measure candidate recall@k, citation validity, missed relevant sources, false evidence, p50/p95 latency, build time, memory, and stale-revision exclusions. Try one improvement at a time and retain it only if it improves measured cases without access or authority regressions. Select a vector implementation and any external graph store after this comparison and free-tier constraints are reviewed with the project owner. Phase 3 implementation and its exit gate are not yet complete.
