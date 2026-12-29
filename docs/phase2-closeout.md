# Incident Evidence Desk — Phase 2 Closeout

**Closeout date:** 29 December 2026  
**Working branch:** `phase2-supabase-preview`  
**Repository:** [VaishaliKumar2502/incident-evidence-desk](https://github.com/VaishaliKumar2502/incident-evidence-desk)

> **Status summary:** Phase 2 implementation and local verification are reported complete. The project owner has also reported that the Preview behavior is working as expected. Production release is a separate gate: confirm the production database configuration and migration state, merge the accepted branch to `main`, and verify the resulting Production deployment before claiming the public release is complete.

This document distinguishes automated local evidence, owner-reported manual behavior, remotely observed deployment metadata, and checks that remain open. A deployment marked `Ready` only means that Vercel completed the deployment; it does not by itself prove application behavior, database readiness, or production correctness.

## 1. Purpose and scope

Phase 2 establishes a durable, versioned evidence corpus and a usable read-only incident-assistance workflow backed by PostgreSQL. The assistant should answer only from authorized, published evidence, preserve source identity and revision information, ask for missing context when necessary, and make the supporting evidence inspectable.

Phase 2 includes:

- Source ingestion, validation and publication into the authoritative PostgreSQL evidence store.
- Published-revision consistency across retrieval, policy checks, answers and citations for a request.
- Read-only evidence access, access control, persona/session isolation and no-discover behavior.
- The `/ask` API and the conversation/history UI, including follow-ups, persistence and diagnostics.
- Time-aware ownership lookup, safe clarification of rollback-approval questions, dependency relationship answers, and claim-level citations.
- Regression tests, Phase 2 evaluation cases, operational documentation and deployment instructions.

Phase 2 does not establish universal semantic entailment or prove operational impact from dependency edges alone. It does not execute incident actions. The database remains authoritative; any future lexical, vector, graph or hybrid retrieval index is derived data, never the system of record.

## 2. Phase boundary and deferred work

The next phase should focus on improving evidence retrieval and matching a user's incident question to the relevant incident facts, not reopening already accepted Phase 2 behavior without a reproducible defect.

Deferred to later phases where applicable:

- Phase 3: retrieval relevance and incident-aware evidence selection, including better identification of a known affected service before describing potential dependency impact; retrieval baselines and ablations.
- Phase 4: more advanced reconciliation, grounding and abstention behavior beyond the established Phase 2 safety contracts.
- Phase 5: additional workflow and tool contracts beyond the current API behavior.
- Phase 6: further UI refinement beyond the tested Phase 2 journeys.
- Phase 7: independent human review, broader evaluation expansion and any additional evaluation frameworks selected by the project.
- Phase 8: deeper load, resilience, caching and production observability work beyond current diagnostics and smoke checks.
- Phase 9: portfolio publication, interview walkthrough and final release rehearsal.

A missing requirement explicitly listed in the existing Phase 2 acceptance matrix must not be deferred merely by relabelling it. If a regression violates an existing contract, fix it in the phase where the contract belongs.

## 3. Architecture and request flow

The intended high-level flow is:

1. Source files are validated and ingested through the Phase 2 ingestion workflow.
2. Validated records and source spans are published to PostgreSQL as a new accepted revision.
3. The `/ask` request establishes the relevant published evidence revision and applies the current access policy.
4. The question/context routing selects an applicable lookup or evidence-answer path.
5. The answer is built from accessible evidence. Claims that cannot be supported must be qualified, clarified or abstained from.
6. The response carries claim-level citation identity and diagnostics where available.
7. Conversation messages, claims and diagnostics are persisted under the documented session/persona rules.
8. The UI renders the answer, adjacent clickable citations, and optional per-response diagnostics. A citation resolves to the actual permitted source/span/version rather than a guessed URL.

The exact implementation details and entry points should be maintained in the source code and current architecture documentation. This closeout document records the acceptance contract rather than duplicating every implementation detail.

## 4. Ingestion and publication operations

Use the repository's current documented commands and scripts rather than manually editing published database rows. Before ingestion or publication:

- Confirm the intended corpus files and manifest entries.
- Validate source formats and required metadata.
- Validate temporal ownership records and reject overlapping authoritative ownership intervals.
- Review import output and errors before publication.
- Publish through the supported ingestion workflow.
- Record the published revision and verify that subsequent reads use it.
- Confirm that a failed import/publication does not partially publish an invalid revision.

The authoritative ownership registry uses effective intervals. At most one approved owner should apply to a given service and instant. An ownership transfer closes the prior interval and begins the next interval atomically. Invalid imported overlaps must be rejected or routed to review; they must not be resolved by arbitrary ordering.

The previously reported local corpus-manifest check succeeded with **31 manifest entries verified**. This is a local check result from the closeout run, not a claim that a remote database has been revalidated during every deployment.

## 5. Database migration inventory and verification

The repository closeout report describes migrations `0001` through `0006`. Confirm exact filenames and purposes against `src/incident_desk/db/migrations/` before treating this inventory as an operational change log; source files are authoritative for the SQL details.

| Migration | Recorded purpose in project history | Deployment status |
|---|---|---|
| `0001_phase2_ingestion.sql` | Phase 2 ingestion and published evidence schema | Previously reported as applied; re-check the target database before release |
| `0002_source_access_events.sql` | Source-access event/access-control support | Previously reported as applied; re-check the target database before release |
| `0003_span_citation_identity.sql` | Stable source-span/citation identity | Previously reported as applied; re-check the target database before release |
| `0004` | Consult the exact migration filename and SQL for its purpose | Do not infer status from file presence |
| `0005_conversation_claims.sql` | Adds persisted claims JSON to demo messages | Previously reported as applied by the project owner; verify target database before release |
| `0006_conversation_diagnostics.sql` | Adds persisted diagnostics JSON to demo messages | The earlier closeout report marked remote application status unverified; verify before relying on diagnostics persistence in production |

Before enabling production PostgreSQL mode, verify all required migration records in `public.schema_migrations`, using the project's documented read-only status procedure, and confirm the expected columns exist. Do not rerun migrations blindly or print connection strings. If a migration is missing, use the documented migration process with an authorized operator connection, then re-check the result.

## 6. Reader role, RLS and session isolation

The reader connection must use the least-privileged credentials documented for the application. Do not configure Vercel with the Supabase owner/admin connection string as the application's reader URL.

The project has a reader setup script at `scripts/phase2_supabase_reader.sql`. Review and verify the actual grants and row-level security policies in the target database. The intended boundary is:

- Evidence tables are readable by the application reader, but evidence mutation is not granted to the reader.
- Conversation access is limited to the applicable session/persona scope.
- A user cannot read or modify another session/persona's protected history.
- Inaccessible records are not exposed through candidate counts, incident identifiers, source titles, approval details or errors that reveal record existence.
- Citation resolution enforces the same access boundary as evidence retrieval.

The earlier closeout report described expected policy and grant counts, but counts in a report are not a substitute for verifying the actual database serving the target deployment.

## 7. Environment configuration

Required environment variable names identified by the project are:

- `INCIDENT_DESK_EVIDENCE_MODE`
- `INCIDENT_DESK_DATABASE_URL`

The production environment should use the documented PostgreSQL evidence mode and the intended restricted reader connection. Confirm the exact connection type, TLS settings and pooling requirements against the current application implementation and deployment runbook. Never commit or put secret values in this document, source code, logs, screenshots or chat messages.

Configure Preview and Production separately in Vercel's Project Settings → Environment Variables. Verify which environments each variable is assigned to. Changing environment variables requires a new deployment to ensure the running deployment uses the new values. During the Vercel metadata check on 29 December 2026, `INCIDENT_DESK_DATABASE_URL` and `INCIDENT_DESK_EVIDENCE_MODE` were found scoped to Preview for `phase2-supabase-preview`; no Production-target entries for these variables were returned. Configure and verify Production values before promoting the application.

## 8. API and conversation contracts

The application exposes `POST /ask` for question handling and `/health` for health/status information as defined by the current implementation.

Phase 2 behavioral contracts include:

- A generic ownership question without a historical time can use the latest applicable published registry record, explicitly labelled as the **latest recorded owner**. It must not imply that this was the owner at an unspecified historical incident time.
- A historical ownership question must use the applicable UTC instant and respect effective-time boundaries. Ambiguous incident-time questions must ask for the missing time/context instead of silently guessing.
- A rollback-approval question must not disclose candidate incident records before adequate context and access authorization are established.
- When the user says they do not know the requested identifier, the assistant should acknowledge this and offer a different concrete route, such as the affected service or approximate time. It must not loop verbatim or disclose hidden candidate records.
- Approval evidence is not evidence that an action was executed. The application is read-only and must never execute a rollback.
- Multi-part questions should distinguish answered from unresolved parts. A response is not complete while a requested part is unsupported or awaiting necessary context.
- Conversation IDs, history metadata, claims, citations and per-response diagnostics must remain associated with the correct conversation and access scope.

## 9. Claim-level citations and evidence display

Every material factual claim in an answer should have an adjacent, clickable citation to the specific supporting evidence. Do not rely on a paragraph-end list of references as a substitute for claim-level support.

A citation should retain the available source identity, version/published revision and relevant span or record identity. The UI should show those details and open the actual supporting evidence. Citation hydration after reopening a conversation must preserve the original claim/source association. Citation links must not expose inaccessible records.

For dependency questions, distinguish:

- Upstream dependencies that provide inputs to the target service.
- Downstream consumers that rely on outputs from the target service.
- An observed incident impact supported by the incident record.
- A potential impact path inferred from a dependency relationship.

A dependency edge alone does not prove a service outage, causal relationship or root cause. When the incident evidence explicitly identifies an affected service, state that fact directly and cite the incident evidence. Where that fact is absent, say so and keep dependency relationships framed as investigation leads.

## 10. Safety, privacy and non-claims

The product provides read-only incident evidence assistance. It does not execute operational remediation or a rollback.

Do not claim that:

- An approval was executed merely because an approval record exists.
- A dependent service failed merely because a dependency edge exists.
- A specific service was the observed incident cause without evidence supporting that causal claim.
- Hidden or inaccessible sources do not exist; the correct behavior is to avoid revealing their existence.
- A source is factually correct merely because it is signed or approved. Authority and factual correctness are distinct.
- A deployment is production-ready merely because its Vercel state is `Ready`.

## 11. Automated verification

The following results were reported by the local Phase 2 closeout run on 29 December 2026. They are historical results from that worktree and should be re-run if code changes afterward.

| Check | Command | Reported result |
|---|---|---|
| Ruff | `uv run ruff check src tests scripts` | All checks passed |
| Corpus manifest | `uv run python scripts/check_corpus_manifest.py` | Manifest OK: 31 entries verified |
| Evaluation definitions | `uv run python scripts/check_phase2_eval.py` | 53 cases, 53 labels, 36 scenarios and 31 manifest entries validated |
| Full test suite | `env -u INCIDENT_DESK_TEST_DATABASE_URL uv run python -m pytest -q` | 168 passed, 1 warning, 16.55 seconds |
| Database-backed evaluation | `uv run pytest -s -q tests/test_phase2_db_ask_eval.py` | 3 tests passed; evaluator reported 53/53 outcomes, 60/60 expected claims/exact texts, 59/59 required citations, 0/29 forbidden citations, and zero reported false assertions, missed abstentions, access leaks, hydration errors or claim-support failures |
| History guard | `node tests/history_guard_smoke.cjs` | Passed |
| History state | `node tests/history_state_smoke.cjs` | All 8 scenarios passed |
| JavaScript syntax | `node --check` on the specified smoke tests and extracted inline script | Passed |
| Documentation links | Link check across the six reported changed/new docs | No broken links reported |

The one reported warning was a Starlette deprecation warning: using `httpx` with `starlette.testclient` is deprecated, with the warning suggesting `httpx2`. It did not fail the test suite. Track this separately as maintenance work unless it becomes incompatible with the supported dependency versions.

The reported database evaluation was a local evaluation against the test database; it does not prove the hosted Preview or Production database is configured correctly. The reported 264.91 ms publish-to-first-observed-answer figure is an informational local observation, not an SLO or load-test result.

## 12. Manual acceptance checklist

Run these checks on the latest Preview deployment while signed in, recording the tested commit SHA. If a check is not actually executed, leave it open rather than marking it passed.

- [ ] `/health` reports a healthy app and the expected evidence mode/revision where the health contract exposes those fields.
- [ ] `Can I roll back?` asks for an incident/context without exposing candidate records, IDs, counts or approval status.
- [ ] `No idea` produces a different, friendly next step without a clarification loop or record-existence leak.
- [ ] A sufficiently contextualized rollback-approval question uses the correct published evidence and action time, cites the record, and never claims execution.
- [ ] `Who owned checkout?` answers using the latest record, labels it as latest, gives the effective time and cites `REG-CHECKOUT@v2#owner_row` where that is the current published record.
- [ ] Historical ownership checks around the 03:00 UTC boundary return the correct owner and citation for each instant.
- [ ] Dependency claims are separate, directionally correct statements with adjacent clickable citations; a dependency edge is not presented as proof of an outage/root cause.
- [ ] Citation links open the correct source/version/span and continue to work after refreshing and reopening conversation history.
- [ ] Conversation history, metadata, claims and diagnostics are correctly persisted and isolated by the applicable persona/session boundary.
- [ ] Diagnostics are collapsed by default and show only the selected response's available diagnostic data.
- [ ] A multi-part question correctly identifies answered and unresolved parts.
- [ ] Restricted personas cannot discover inaccessible evidence through answers, citations, history or errors.

The project owner reported on 29 December 2026 that the Preview behavior was working as expected. This closeout record does not claim that every checklist item was independently exercised by the author of this document.

## 13. Observability and diagnostics

The UI exposes response-specific diagnostics in a collapsed section. Diagnostic values must come from the current response/message, be appropriately allowlisted, and must not be borrowed from adjacent turns. Legacy messages without persisted diagnostic data should be identified as not recorded rather than populated with invented metrics.

Use the deployment's runtime logs and the documented troubleshooting procedure to investigate API failures, database connection problems, query timeouts, missing citations and persistence warnings. Do not log connection strings, credentials, hidden source content or sensitive user/session tokens.

## 14. Deployment runbook and current deployment snapshot

### Preview

As of the Vercel deployment metadata check on 29 December 2026:

- Project: `incident-evidence-desk`
- Git branch: `phase2-supabase-preview`
- Latest Preview SHA observed: `1006f53b77f049db730896f6123c22f35e643b94`
- Commit message: `Completing phase 2 rollback conversatrion fixes`
- Vercel state: `READY`
- Deployment URL: <https://incident-evidence-desk-l3bj19xda.vercel.app>
- Inspector: <https://vercel.com/vaishaligupta2502-4139s-projects/incident-evidence-desk/FD9YnMuGqKB2Q3U5SqjGP6eF3qYD>

The project owner reports the Preview is behaving as expected. Confirm the SHA again in Vercel after pushing the final documentation commit; that push should trigger a newer Preview build.

### Production before promotion

As of the same Vercel metadata check:

- Git branch: `main`
- Latest Production SHA observed: `7be8c2b76dc0cbccce3adcdec07387c0ec96fe22`
- Commit message: `Adding changes regarding postgres db server and ingestion`
- Vercel state: `READY`
- Deployment-specific URL: <https://incident-evidence-desk-jqm5fkijr.vercel.app>
- Inspector: <https://vercel.com/vaishaligupta2502-4139s-projects/incident-evidence-desk/BFXgC2G1oxqf3jpbphQhf46ca3n1>

This is the older Production deployment, not evidence that the latest Phase 2 code is already in Production. The stable project domain is <https://incident-evidence-desk.vercel.app>; verify which deployment it aliases to after promotion. The Vercel environment metadata check also returned no Production-target entries for `INCIDENT_DESK_DATABASE_URL` or `INCIDENT_DESK_EVIDENCE_MODE`, so the PostgreSQL Production configuration is an explicit release gate.

### Release procedure

1. Review and commit the final Phase 2 changes on `phase2-supabase-preview`.
2. Push the branch and wait for Vercel Preview to become `Ready` for the exact commit SHA.
3. Confirm required migration status, reader grants/RLS, and the intended production database URL before enabling PostgreSQL mode in Production.
4. Verify Vercel Production environment variables are configured for the Production environment, with restricted reader credentials and the expected evidence mode. Do not use an owner/admin connection string as the app reader URL.
5. Open a GitHub pull request from `phase2-supabase-preview` to `main`. Review changed files and checks before merging.
6. Merge only after acceptance gates pass. Vercel should create a Production deployment from `main` according to the project's current Git integration.
7. Confirm the new Production deployment SHA equals the merged `main` commit and that the deployment is `Ready`.
8. Open the stable Production domain and manually repeat the critical rollback privacy, ownership, citation and conversation-persistence tests against Production. Check health/evidence mode and verify that the app is not silently using fixture evidence.
9. Record the Production SHA, URL, tested database revision, test outcome and any remaining limitations here or in the release log.

If Production variables are updated, trigger a fresh deployment so that the running deployment receives the updated configuration. Do not create a public share link or weaken deployment protection as a testing shortcut.

## 15. Acceptance status and closure decision

Status values mean: **Verified** = backed by a recorded check/result; **Implemented but not verified** = code or documentation is present but the required evidence is missing; **Open** = a required gate remains; **Deferred to a later phase** = explicitly outside Phase 2 scope.

| Acceptance item | Status | Evidence / next action |
|---|---|---|
| Phase 2 local implementation and regression coverage | Verified (reported) | Closeout run reported 168 passing tests and supporting checks; rerun if code changes afterward |
| Corpus manifest and Phase 2 evaluation definitions | Verified (reported) | 31 manifest entries; 53 cases, 53 labels, 36 scenarios |
| Rollback clarification and no-discover behavior | Verified (reported locally; Preview behavior owner-reported) | Regression suite and owner-reported Preview use; retain manual acceptance evidence |
| Latest-owner behavior and temporal ownership | Verified (reported locally; Preview behavior owner-reported) | Latest record behavior and historical boundary cases reported passing |
| Claim-level citation implementation and conversation persistence | Verified (reported locally; Preview behavior owner-reported) | DB evaluation and history smokes reported passing; click-through must be exercised in the actual browser/Production |
| Phase 2 documentation | Implemented but not verified in the GitHub branch | Ensure this file and associated reconciled docs are committed and pushed |
| Migration `0006` on the database serving the intended deployment | Open unless rechecked | Verify `schema_migrations` and required column before production release |
| Actual production database mode and reader/RLS permissions | Open | Verify Production environment variables and database/security state |
| Final branch Preview at the exact closeout commit | Open until redeployed | Verify new SHA, `Ready` status and manual acceptance after the docs commit |
| Production deployment of the merged Phase 2 commit | Open | Merge reviewed PR to `main`; verify new Production SHA and app behavior |
| Independent Playwright browser suite | Implemented but not verified / tooling gap | Playwright was unavailable in the reported run; manual browser checks are required unless a supported runner is installed |
| Independent human review of all evaluation labels | Deferred to a later phase | The closeout run reported all 53 labels had `reviewed: false` |
| Better incident-aware retrieval of known impact facts | Deferred to a later phase, unless required by an existing Phase 2 acceptance criterion | Phase 3 retrieval and answer-composition work |
| Vector/graph retrieval, broader RAG evaluation and load/resilience work | Deferred to a later phase | Follow the project roadmap; keep PostgreSQL published records authoritative |

### Closure decision

The local Phase 2 implementation can be treated as complete based on the reported local results and project-owner Preview feedback. Do not describe the public Production release as complete until the production migration/configuration checks, promotion, and post-deploy acceptance checks pass. Once these release gates are recorded, close Phase 2 and proceed to Phase 3; do not reopen Phase 2 for planned retrieval improvements unless an existing Phase 2 requirement demonstrably fails.
