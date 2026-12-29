# Phase 2 closeout (29 December 2026)

Consolidated closeout record for Phase 2 of **Incident Evidence Desk**. Every status below is tied to what was actually executed or observed. Dated observations from earlier sessions are preserved in the linked historical docs and are not rewritten as current facts.

**Repository state during this closeout:**
- Branch: `phase2-supabase-preview`
- Committed HEAD: `c39b749c8db626f38149be5782a746bbe1afab3e` (`Fix Phase 2 clarification and test configuration`), equal to `origin/phase2-supabase-preview`.
- `origin/main`: `7be8c2b76dc0cbccce3adcdec07387c0ec96fe22`.
- Working tree at closeout verification: **uncommitted** modifications to `src/incident_desk/api.py`, `src/incident_desk/db/ask.py`, `tests/test_phase2_acceptance_15.py`, and `tests/history_state_smoke.cjs`, plus documentation updates (`README.md`, `docs/progress.md`, `docs/phase2-exit-matrix.md`, `docs/phase2-chat-acceptance.md`, `docs/phase2-public-demo-runbook.md`, and this file).
- **No commit, push, merge, Vercel deployment, or remote Supabase migration/DDL was performed in this closeout.** Uncommitted local results are not claims about any hosted URL.

---

## 1. Scope and Phase 0–Phase 2 traceability

- **Phase 0 (design & scoping):** product master plan v2.4, requirements annex, journeys/scenarios/source inventory/FR/QR/C1–C25 matrices, corpus blueprint, T-01–T-19 spike cards, D-01–D-16 decisions, and cost/quota estimates (`Incident_Evidence_Desk_Master_Plan.md`, `docs/phase0-review.md`, `docs/matrices.md`, `docs/corpus-blueprint.md`, `docs/decisions.md`, `docs/estimates.md`). Later owner decisions supersede earlier product proposals; course obligations in `GenAI_M14_Capstone_Scenario.pdf` are tracked separately.
- **Phase 1 (fixture vertical slice & non-functional spikes):** Phase 1 fixture adapter (`src/incident_desk/fixtures.py`, `src/incident_desk/router.py`), persona/authority/time policy rules (fictional incident date `2026-03-01` UTC, Team Blue → Team Green registry cutover, signed approval/revocation metadata, runbook steps classified diagnostic vs state-changing), simulated personas (D-04 disclosure levels: public `no_discover`, `discover_only`, on-call, security reviewer), structured telemetry, lexical baseline E7 (`docs/phase1-e7-case-set.json`), and local spikes E2/E3/E5/E6/QR-12–QR-15 (`docs/phase1-design-decisions.md`, `docs/phase1-implementation-notes.md`, `docs/phase1-demo-and-telemetry.md`).
- **Phase 2 (versioned corpus, PostgreSQL authority, DB-backed `/ask`, conversation persistence, public preview slice):** original synthetic corpus under `data/corpus/base/` (15 base source files) and isolated `data/corpus/variants/`, reproducible `data/corpus/manifest.json` (31 entries), `eval/` (53 cases, 53 labels, 36 scenario definitions, dev 30 / held-out 23 split), controlled ingestion/publish CLI (`scripts/phase2_ingest.py`), PostgreSQL migrations `0001`–`0006`, `/ask` pinned to one published revision with citation hydration and simulated-persona access policy, server-persisted anonymous browser conversations with RLS, and the single-page question-only chat UI on FastAPI (`/`).
- **Explicitly outside Phase 2:** vectors/embeddings, semantic reranking, agent loops, derived serving indexes and index-watermark consistency, bounded LFU cache (confirmed Phase 8 requirement, D-10), real user authentication/RBAC, multi-tenant isolation, real incident execution or rollback tooling, and production SLO/uptime guarantees.

## 2. Architecture and serving paths

- **Entrypoint:** root `app.py` inserts `src` on `sys.path` and exposes `incident_desk.api:app` (FastAPI `0.2.0`). `pyproject.toml` sets `[tool.pytest.ini_options] pythonpath = ["src", "."]` so both `incident_desk` and `scripts.phase2_ingest` import cleanly under pytest and plain local invocation.
- **Evidence mode selection (`api._db_url`):**
  - If `INCIDENT_DESK_DATABASE_URL` is set → database path. `/ask` opens one connection and runs `handle_db_request` inside a single `REPEATABLE READ READ ONLY` transaction, pinning one published corpus revision (`published_revision_pointer` / `corpus_revisions` / `corpus_revision_members`). Response `basis.evidence_mode` is `"published_postgres_revision"` with integer `basis.revision_id`.
  - If `INCIDENT_DESK_DATABASE_URL` is unset AND (`VERCEL` is set OR `INCIDENT_DESK_EVIDENCE_MODE == "postgres"`) → `RevisionUnavailableError` → HTTP `503` (`outcome: "UNAVAILABLE"`, `basis.error: "unavailable"`). Hosted mode **fails closed** and never silently falls back to fixtures.
  - Only when no DB URL is set and neither hosted flag is active → Phase 1 fixture engine (`router.handle_request`), `basis.mode: "fixture"`, intended for local development/unit tests only.
- **Conversation persistence:** active only when `INCIDENT_DESK_DATABASE_URL` is configured and a session token is present (header `X-Demo-Session` or body `session_token`) or `conversation_id` is supplied. Evidence queries and conversation writes use separate transactions; conversation write failure rolls back cleanly and returns `conversation_warning` alongside a valid `200` answer.
- **Psycopg settings (`src/incident_desk/db/postgres.py`):** `dict_row`, `prepare_threshold=None` (compatible with Supabase transaction pooler), `connect_timeout=5`. No long-lived application connection pool is created in the serverless function.

## 3. Database migrations and schema inventory

All six migrations live in `src/incident_desk/db/migrations/` and are applied in sorted filename order by `apply_migrations(url)` (`src/incident_desk/db/postgres.py`). `apply_migrations` runs inside one transaction with `SELECT pg_advisory_xact_lock(913072115)` to serialize concurrent runners, creates `schema_migrations(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())` if absent, skips versions already recorded in `schema_migrations`, executes each pending `.sql` file, and inserts its filename into `schema_migrations`. `migration_status(url)` returns `{"applied": [...], "pending": [...], "migrations": [...]}` (note: it runs `CREATE TABLE IF NOT EXISTS schema_migrations`, so call it with the operator admin connection, not the reader role).

| Version (exact filename) | Purpose and objects |
| --- | --- |
| `0001_phase2_ingestion.sql` | Core schema and `schema_migrations`. Evidence/authority tables: `source_versions` (immutable metadata, `content_sha256`, time columns, `status` in `accepted`/`quarantined`/`withdrawn`/`corrected`, `UNIQUE(source_id, version_id)`), `source_spans` (`locator_type`, `locator`, `text`), typed fact tables `ownership_records`, `alert_records`, `approval_grants`, `approval_revocations`, `roster_records`, `dependency_edges`, plus `import_attempts` (audit/quarantine ledger), `corpus_revisions`, `corpus_revision_members`, and singleton `published_revision_pointer`. |
| `0002_source_access_events.sql` | Append-only `source_access_events(source_version_id, access_rule, changed_at_utc)` with index `idx_source_access_latest(source_version_id, id DESC)` so access tightening/restriction applies immediately to every pinned revision without mutating immutable source metadata. |
| `0003_span_citation_identity.sql` | Adds logical citation identity columns to `source_spans`: `citation_source_id`, `citation_version_id`, `citation_span_id`, plus unique index `idx_source_spans_logical_citation`, so one physical CSV/JSONL file can yield multiple independently cited records (`SOURCE@vN#span`). |
| `0004_demo_conversations.sql` | `demo_conversations` (`conversation_id UUID`, 64-char `session_token_hash`, `persona`, `context_json`, `pending_question`, `pending_missing`, timestamps, `UNIQUE(conversation_id, session_token_hash)`) and `demo_messages` (`message_id BIGSERIAL`, composite FK `(conversation_id, session_token_hash)` `ON DELETE CASCADE`, `seq`, `role` in `user`/`assistant`, `content`, `citations_json`, `outcome`, `complete`, `basis_json`, `UNIQUE(conversation_id, seq)`). Enables RLS on both tables and creates `SECURITY DEFINER` `prune_expired_conversations(interval DEFAULT interval '7 days')` with fixed `search_path = pg_catalog, pg_temp` and `REVOKE ALL ... FROM PUBLIC`. |
| `0005_conversation_claims.sql` | Additive `ALTER TABLE demo_messages ADD COLUMN IF NOT EXISTS claims_json JSONB NOT NULL DEFAULT '[]'::jsonb` to preserve structured per-claim citations and basis on conversation reopen. Unchanged in this closeout. |
| `0006_conversation_diagnostics.sql` | Additive `ALTER TABLE demo_messages ADD COLUMN IF NOT EXISTS diagnostics_json JSONB NOT NULL DEFAULT '{}'::jsonb` for per-answer diagnostics. Table-level grants and existing RLS policies cover the column. Already committed in `c39b749`; **unchanged in this closeout**. |

**Remote migration status (explicit non-claim):**
- `0001`–`0006` are verified by tests applied to **disposable local PostgreSQL clusters/schemas only** (tests never point at hosted Supabase).
- Local RLS/grant tests in `tests/test_phase2_conversation_rls.py` execute the repository SQL against a local non-superuser login role and verify policies and privileges.
- **Whether hosted Preview Supabase has `0006_conversation_diagnostics.sql` applied is UNVERIFIED in this closeout** — no remote `schema_migrations` query, `migration_status`, or SQL Editor execution was run against Supabase.
- Prior docs recorded that hosted Supabase had `0004`/`0005` applied; treat even that as a prior operator report, not a fresh observation. Until `0006` is applied remotely, deployed code that writes `diagnostics_json` fails `append_turn`, rolls back the turn write, and returns `200` with `conversation_warning` and **no** saved turns (existing DB rows are unaffected).

## 4. Reader role, grants, and Row-Level Security (`scripts/phase2_supabase_reader.sql`)

Run once in the target Supabase project's SQL Editor **after** migrations and base publication, using the SQL Editor owner connection. The script creates a passwordless `incident_desk_reader LOGIN` role if missing (never overwrites an existing password); set the password privately afterward with psql `\password incident_desk_reader`.

- **Schema/sequence/function privileges:**
  - `USAGE` on the target schema (in practice `public`), `CONNECT` on database `postgres`.
  - `USAGE, SELECT` on sequence `demo_messages_message_id_seq` (required for `BIGSERIAL` inserts into `demo_messages`).
  - `EXECUTE` on `prune_expired_conversations(interval)` (the only delete path; `SECURITY DEFINER` with fixed `search_path`, seven-day default cutoff, called opportunistically on conversation creation).
  - `ALTER ROLE incident_desk_reader SET default_transaction_read_only = off` — required only so session-scoped conversation inserts/updates succeed; evidence safety comes from table grants and read-only transactions, not role-wide read-only.
- **Table privileges (least privilege):**

| Table group | Tables | SELECT | INSERT | UPDATE | DELETE |
| --- | --- | --- | --- | --- | --- |
| 12 evidence tables | `source_versions`, `source_spans`, `ownership_records`, `alert_records`, `approval_grants`, `approval_revocations`, `roster_records`, `dependency_edges`, `source_access_events`, `corpus_revisions`, `corpus_revision_members`, `published_revision_pointer` | Yes | No | No | No |
| Conversations | `demo_conversations` | Yes | Yes | Yes | No |
| Messages | `demo_messages` | Yes | Yes | **No** | No |

  - Because `0005` and `0006` add columns to `demo_messages` (`claims_json`, `diagnostics_json`), the existing table-level `SELECT, INSERT` grant automatically covers both columns — no grant edit is needed for `0006`, and `demo_messages` never gains `UPDATE`.
- **RLS policies (all scoped `TO incident_desk_reader`):**
  - All 12 evidence tables: `incident_desk_reader_select` (`FOR SELECT ... USING (true)`). Without this policy, table `SELECT` grants return zero rows under Supabase-enabled RLS. This policy applies **only** to the server-side DB login `incident_desk_reader`, never to Supabase `anon` or `authenticated` API roles. Simulated persona filtering is still enforced in the FastAPI resolver (`db_access_decision`).
  - `demo_conversations` and `demo_messages`: **five** command-specific policies total, all requiring `session_token_hash = current_setting('app.session_token_hash', true)`:
    - `demo_conversations`: `_select` (`USING`), `_insert` (`WITH CHECK`), `_update` (`USING` + `WITH CHECK`).
    - `demo_messages`: `_select` (`USING`), `_insert` (`WITH CHECK`).
    - Any legacy permissive policy named `incident_desk_reader_conversation` (`USING (true)`) is dropped by the script. Expected verification counts: `reader_select_policies = 12`, `conversation_scoped_policies = 5`, `permissive_policies = 0`.
- **Application binding of RLS context:** every operation in `src/incident_desk/db/conversations.py` calls `bind_session(conn, token_hash)`, which executes transaction-local `set_config('app.session_token_hash', %s, true)` (`is_local = true`, cleared at commit/rollback). Queries also include explicit `session_token_hash` and `persona` predicates. Direct `get_conversation`/`_load` filters by `(conversation_id, session_token_hash)` and, when supplied, `persona`.
- **Evidence read-only enforcement in app:** `/ask` runs inside `REPEATABLE READ READ ONLY`; `0001`–`0005` schema and `scripts/phase2_supabase_reader.sql` are unchanged by this closeout's code edits.
- **Supabase Data API:** direct Postgres is used (psycopg), never Supabase REST/GraphQL. Operator runbook requires turning **Enable Data API off** under Integrations > Data API on the dedicated demo project so tables are not exposed to PostgREST/GraphQL.

## 5. Environment variables (names only — never values in docs/git)

| Variable name | Where read | Meaning and safety rule |
| --- | --- | --- |
| `INCIDENT_DESK_DATABASE_URL` | `src/incident_desk/api.py`, `src/incident_desk/db/postgres.py` | Primary database URL. On Vercel serving (Preview/Production): **must** be the pooled (port 6543) `incident_desk_reader.<project-ref>` URL with percent-encoded password, never `postgres`, `service_role`, or `anon`. On operator Mac for `scripts/phase2_ingest.py`: private direct/session-pooler admin URL (port 5432 or direct). |
| `DATABASE_URL` | `src/incident_desk/db/postgres.py` (`database_url()`) | Fallback URL for operator CLI/tests only if `INCIDENT_DESK_DATABASE_URL` is unset. `/ask` (`api._db_url`) reads **only** `INCIDENT_DESK_DATABASE_URL`. |
| `INCIDENT_DESK_EVIDENCE_MODE` | `src/incident_desk/api.py` (`_db_url`) | Set to `"postgres"` in hosted environments as explicit intent marker; combined with missing `INCIDENT_DESK_DATABASE_URL` triggers fail-closed `503` rather than fixture fallback. |
| `VERCEL` | `src/incident_desk/api.py` (`_db_url`) | Platform-set flag on Vercel. Presence with missing `INCIDENT_DESK_DATABASE_URL` also triggers fail-closed `503` (no fixture fallback in hosted runtime). |
| `INCIDENT_DESK_TEST_DATABASE_URL` | `tests/test_phase2_postgres_ingestion.py`, `tests/conftest.py` | Optional **external test-only** base DSN for creating isolated `ied_test_<hex>` schemas. Unset (`env -u INCIDENT_DESK_TEST_DATABASE_URL`) makes fixtures bootstrap a disposable local PostgreSQL cluster under `/tmp` with local socket trust auth and `search_path` isolated per run. Never set this to shared/hosted Supabase. |

Rules: connection strings, passwords, session tokens, and Vercel tokens never appear in SQL files, Git, logs, structured diagnostics, or chat. Passwords for `incident_desk_reader` are set via `psql \password` interactively. URL-encode reserved password characters when constructing pooled DSNs.

## 6. HTTP API and conversation contracts

All request bodies use Pydantic models with `extra: "forbid"` (`422` on unknown fields or `min_length`/`max_length` violations).

### Endpoints

| Method & path | Auth/session input | Success | Error codes |
| --- | --- | --- | --- |
| `GET /health` | None | `200 {"status": "ok"}` (liveness only — does **not** prove DB configured or revision pinned) | None |
| `POST /ask` | Optional `X-Demo-Session` header or `session_token` body field; simulated `demo_persona` (default `on_call_engineer`; alias `viewer`) | `200` for `ANSWERED`, `CLARIFICATION_NEEDED`, `INSUFFICIENT_EVIDENCE`, `ACCESS_REQUIRED`, `NEEDS_REVIEW`, `UNSUPPORTED_REQUEST` (even when `complete: false`) | `400`/`404` via `_bad_session` (`404 {"error": "conversation_not_found"}` for bad UUID, missing session token, cross-session or cross-persona `conversation_id`); `422` `invalid_timestamp` (offsetless ISO `YYYY-MM-DDTHH:MM[:SS]` lacking `Z`/`±HH:MM`, or unparseable explicit `event_time`/`action_time`/`as_known_at_utc`); `422` schema; `503` `UNAVAILABLE` (missing DB in hosted mode, DB/`RevisionUnavailableError`, or `429` simulated inference quota seam with `basis.error: "quota_exhausted"`) |
| `POST /conversations` | `ConversationBody{persona, session_token?}` + optional `X-Demo-Session` | `201` full conversation object | `400 {"error": "invalid_persona"}` if `persona` not in `{public, discover_only_engineer, on_call_engineer, security_reviewer}`; `404` missing/invalid session token; `503` no DB or DB error |
| `GET /conversations?persona=...` | `X-Demo-Session` header (`persona` query default `on_call_engineer`) | `200 {"conversations": [...]}` — only conversations with `>=1` message for this token hash + persona, max 30, ordered `updated_at_utc DESC, last_message_id DESC NULLS LAST, conversation_id DESC` | `400 invalid_persona`, `404` missing token, `503` |
| `GET /conversations/{conversation_id}?persona=...` | `X-Demo-Session` header | `200` full conversation (`messages: []` allowed for an owned zero-message row) | `400 invalid_persona`, `404 conversation_not_found` (cross-session, cross-persona, unknown ID, invalid UUID, missing token), `503` |
| `GET /metrics?persona=...` | Simulated persona query param | `200` process-local `TelemetryStore` aggregate counters for that persona (`no_discover` filtered) | None |
| `GET /dashboard` | None | `200` HTML operator metrics page (`Aggregate demo metrics (this server instance, selected persona - not per-answer)`) | None |
| `GET /` | None | `200` `DEMO_HTML` chat UI | None |

### `POST /ask` request and response fields

- **Request fields:** `question` (1–500 chars, required), `incident_id`, `service_id` (alias `service`), `incident_time` (alias `event_time`), `action_time`, `action` (alias `proposed_action`), `as_known_at_utc`, `time_view` (`latest_available`, `as_known_at_T`, etc.), `demo_persona`/`viewer`, `conversation_context` (client-side hint dict), `pending_question`, `pending_missing`, `conversation_id`, `session_token`.
- **Response fields** (`AskResponse.to_dict()` + API additions):
  - `outcome` (`Outcome` string), `complete` (bool), `request_id`.
  - `claims`: list of `{claim_type, status, text, display_text, citations, relevant_times, basis}`. Each citation is `{source_id, version_id, span_id, span_text?, locator?}` — `span_text`/`locator` are attached **only** if `(source_id, version_id)` is in `resp.resolved_records` and `access_fn(demo_persona, rec).can_read`.
  - `unresolved`: list of `{task, status, reason, missing?}`.
  - `basis`: DB mode includes `evidence_mode: "published_postgres_revision"`, `revision_id`, `time_view`, `as_known_at`, `as_known_at_utc`, `snapshot_at` (`None` for latest), `question_kind` (list of task names), `demo_persona_simulated: true`, and optional `impact_note`. Sentinel `9999-12-31T23:59:59Z` is stripped (`_strip_public_cutoff`) and never exposed as a real timestamp.
  - `safe_next_step`: action guidance (for non-authorized rollback: `"Do not execute rollback. Contact and verify with the incident commander; use approved diagnostics only."`).
  - `diagnostics`: `{request_id, duration_ms, stages, visibility_note}` — for `no_discover` persona, stage `detail`s are replaced with `{"redacted": "hidden_by_policy"}` and `access: "no_discover_redacted"` is added.
  - `conversation_context`: `{service_id?, incident_id?}` inferred/known context for client continuity.
  - `conversation_id` (nullable) and, when persisted, `conversation` (`conversation_id`, `persona`, `context`, `pending_question`, `pending_missing`, `created_at`, `updated_at`, `messages[]` where each message has `message_id`, `seq`, `role`, `content`, `citations`, `claims`, `outcome`, `complete`, `basis`, `diagnostics`). On persistence failure: `conversation_warning: "Conversation could not be saved; retry if you need to reopen it later."` and no partial rows.

### Conversation lifecycle and pending-clarification contract

- **Lazy atomic creation:** the browser never pre-POSTs `/conversations` on New question. `/ask` creates a conversation row (if `conversation_id` is null and `demo_persona` is one of the four `DEMO_PERSONAS`) and appends the user + assistant pair in one transaction (`_persist_turn_atomic` → `append_turn` assigns `seq` 1, 2, …). On `422`/`503` or failed append, zero rows are committed (no empty or half-turn conversations). `POST /conversations` remains available for explicit API callers and returns `201` even with `messages: []`.
- **Non-empty sidebar rule:** zero-message conversations are never auto-deleted, are omitted from `GET /conversations`, and remain readable by ID by their owning session+persona. `prune_expired_conversations` deletes rows idle >7 days opportunistically.
- **Pending state:** when unresolved items carry a `missing` field (`service_id`, `incident_id`, `event_time`, `action_time`), `demo_conversations` stores `pending_question` (original question `req.question`) and `pending_missing`. Replies classified by `is_clarification_reply` combine original intent with extracted follow-up context via `infer_context`. `is_latest_accept` on `pending_missing` in `{event_time, action_time}` sets `time_view="latest_available"` and clears explicit times without inventing a historical timestamp. Unknown replies are intercepted in `api.py` before context inference and keep `pending_question`/`pending_missing` unchanged.
- **Conversation identity UI rules (verified in Node VM smokes, not real browser):** `localStorage['incident-desk-demo-session-v1']` holds an anonymous random token sent as `X-Demo-Session`; legacy `incident-desk-demo-questions-v1` storage is deleted. On load, a restoring indicator disables Send, and only the remembered active ID is restored if it is a non-empty row in the current persona's list (never `items[0]` fallback). New question aborts in-flight asks and clears DOM/dialog/diagnostics locally with zero network POST. Persona switch clears rendered content, citations, open dialog, and remembered active synchronously; stale list/reopen/ask responses are dropped via `AbortController` + generation counters.

## 7. Citation identity, per-claim UI rendering, and dependency claims

### Citation identity and hydration

- Logical label format is `source_id@version_id#span_id`, e.g. `REG-CHECKOUT@v1#owner_row`, `REG-CHECKOUT@v2#owner_row`, `APR-INC104-ROLLBACK@v1#grant`, `APR-INC104-ROLLBACK-REV@v1#revocation`, `RB-CHECKOUT-TIMEOUT@v3#diagnostics`, `NOTE-INC104-RESTRICTED@v1#summary`, and dependency spans `DEP-CHECKOUT-PAYMENTS@v1#edge` (`row:1`), `DEP-CHECKOUT-ORDERS@v1#edge` (`row:2`), `DEP-CHECKOUT-INVENTORY@v1#edge` (`row:3`), `DEP-AUTH-CHECKOUT@v1#edge` (`row:5`), `DEP-CATALOG-CHECKOUT@v1#edge` (`row:6`).
- Logical IDs come from `citation_source_id`/`citation_version_id`/`citation_span_id` (`0003`), decoupling multi-record CSV files from their physical filename. Excerpts shown in the UI come from database `source_spans.text` hydrated in `api.py` **only** from `resp.resolved_records` that pass `access_fn(demo_persona, rec).can_read` — never from user text or fabricated strings. `AskResponse.to_dict()` never serializes `resolved_records` (no raw row dump to clients).
- Reopening a conversation re-hydrates citations from stored `claims_json` (and `citations_json`) against the current published snapshot and the caller's current access policy, so newly restricted or cross-persona content is not rendered.

### Per-claim clickable citations (Section 4 closeout behavior)

- In `renderClaimsInto(container, claims, content, citations)` (used by both live `render` and `renderStoredMessages`):
  - If `msg.claims` is non-empty, each claim renders as its own `<span class="claim-part">` block containing its `display_text || text` followed by an adjacent citation `<button type="button">` for each of **that claim's** `citations`. Separating space text nodes are inserted between blocks.
  - Each button registers `btn.addEventListener('click', () => showCitation(label, cit))` and records `citationRevisions[label] = revId` from the message's `basis.revision_id`, so reopened and live answers resolve published revision correctly without global mutable cross-talk.
  - Only when a message has no structured `claims` does it fall back to rendering `content` plus the message-level `citations` list (`.stored-citations`).
- **Citation `<dialog>` (`#evidenceDialog`)** — populated with safe DOM APIs (`textContent` / input `.value`, never `innerHTML` for evidence text):
  - Title: exact logical label (`label`).
  - Body excerpt: exact hydrated `cit.span_text` (`span.textContent = cit.span_text`), guarded so missing `span_text` is never shown as an empty/passing claim.
  - Metadata line (`.hint.evidence-meta`): `Source: <source_id> · Version: <version_id> · Span: <span_id>` and, when known, ` · Published revision: <revId>`.
  - Locator line: `Locator: <locator>` (`row:N`, page/line/section locator, etc.).
  - Dialog closes on Escape/native close and its content is cleared on New question, persona switch, and new ask start.
- **Dependency impact claims (`_dependencies_claim`):**
  - Non-eval general impact question `"What dependencies could be affected by the checkout incident?"` returns **5 individual `dependency_impact` claims** for `on_call_engineer` and `security_reviewer`, one per unique relationship `(from_service, to_service, direction, relation)`:
    1. `payments` → upstream dependency of checkout (`depends_on`, `row:1`, `DEP-CHECKOUT-PAYMENTS@v1#edge`)
    2. `orders` → downstream consumer fed by checkout (`feeds`, `row:2`, `DEP-CHECKOUT-ORDERS@v1#edge`)
    3. `inventory` → upstream dependency of checkout (`depends_on`, `row:3`, `DEP-CHECKOUT-INVENTORY@v1#edge`)
    4. `auth` → upstream input to checkout (`authenticates`, `row:5`, `DEP-AUTH-CHECKOUT@v1#edge`)
    5. `catalog` → upstream input to checkout (`provides_product_data`, `row:6`, `DEP-CATALOG-CHECKOUT@v1#edge`)
  - Each claim carries **exactly its own one citation** (`item_cites = [_citation(rec, "edge")]`) and `basis.relationships[0]` (with `from_service`, `to_service`, `direction`, `relation`, `citation`) plus `basis.impact_note`.
  - Each claim sentence uses direction-correct wording (`... depends on X as an upstream dependency of checkout (...)`, `... feeds Y downstream (...); Y is a downstream consumer of checkout and could be affected if checkout degrades`, `... is an upstream input to checkout (...); ... provides this input to checkout`).
  - Top-level `basis.impact_note` is lifted from `impact_notes[0]` in `handle_db_request` and states that edges are potential impact paths/investigation leads, not observed service failures or proven root cause. UI helper `appendImpactNote(container, basis)` renders `basis.impact_note` **once** as `<p class="impact-note">` below the claims in both live and reopened views, and `/ask` persistence appends it once to `assistant_content` (deduped).
  - **Verbatim eval contracts preserved:** C25 (`Which services does checkout depend on?`) and C26 (`What upstream systems should we check for checkout?`) return their exact single-claim labeled strings, and C27 (`dependency_root_cause` on payments latency warning → does not prove root cause) is untouched. The 53-case eval confirms `60/60` exact claim text matches and `59/59` required citations.
  - For `public` (`no_discover`) and `discover_only_engineer` on the restricted/non-discoverable dependency evidence gate, dependency impact returns non-leaking `INSUFFICIENT_EVIDENCE` (or `ACCESS_REQUIRED` for discover-only unreadable records) with **zero** `DEP-*` labels and zero hydrated spans.

## 8. Clarification, temporal semantics, ownership, and approval rules

### Non-leaking rollback clarification (Section 2 closeout behavior)

- **Initial question** `"Can I roll back?"` (missing incident ID, service, and time) returns `CLARIFICATION_NEEDED` (`complete: false`, `pending_missing: "incident_id"`, `pending_question: "Can I roll back?"`) with a focused question asking for the incident ID **and** offering the alternative of the affected service plus approximate UTC time or alert/symptom.
- **No pre-evidence disclosure:** `_candidate_incidents_for_approval` and all candidate-suggestion blocks were removed from `src/incident_desk/db/ask.py`. Before the user supplies identifying context, responses contain **no** candidate incident IDs, **no** count or existence statements about matching records ("matching incident", etc.), **no** approval status, and **no** source excerpts. Tests explicitly assert absence of `INC-\d+` identifiers the user did not supply and absence of `"matching incident"`.
- **Unknown/uncertain replies** (`is_unknown_reply`, e.g. `"No idea"`, `"I'm not sure"`, or repeat/decline patterns handled by `unknown_reply` in `api.py`):
  - Never repeat the prior clarification verbatim; always acknowledge naturally (`"No problem..."` / `"No problem — you don't need the exact incident ID."`), never use stock `"provide the missing detail"` or `"start a new question"`, and contain a single concrete follow-up question (`unknown_msg.count("?") == 1`).
  - For `pending_missing == "incident_id"`: if service is already known, asks approximately when (UTC) the `<service>` incident occurred or what alert was seen; otherwise asks which service was affected by the incident they want to roll back.
  - Preserves `conversation_id`, `pending_question`, and `pending_missing` and persists into the same conversation when session/context allows; `len(list(GET /conversations?persona=...))` stays 1 for the continued thread. UI renders the message **once** (dedupe via `claimTexts` for claims/`safe_next_step`/`unresolved`).
- **Progressive narrowing:** user supplies service (`checkout`) → asks incident/time context for checkout (`service_id` in `conversation_context`); user supplies `INC-104` (still missing time) → clarifies `action_time` (`pending_missing: "action_time"`, `pending_question` still original), no approval claim yet; user supplies `2026-03-01T02:50:00Z` → returns `ANSWERED` with `complete: true`, cleared pending fields, exact citation `APR-INC104-ROLLBACK@v1#grant`, and approval-at-time wording.
- **Approval ≠ execution (always):** rollback claims state what recorded grants/revocations authorize or fail to authorize at the specified time; the system never executes a rollback, never equates a recorded approval with action execution, and on not-authorized outcomes sets `safe_next_step` to `"Do not execute rollback..."`. Runbook `"restart service"` is classified state-changing procedure guidance, never permission to act.

### Generic ownership default vs historical clarification (Section 3 closeout behavior)

- **Generic ownership without time or historical marker** (tested verbatim with `"Who owned checkout?"`, `"Who was the owner of checkout?"`, `"Who owns checkout?"`, and C05 `"current owner"` phrasing — i.e. `task.name == "ownership"`, no `event_time`, `time_view` latest or no historical markers and not partial clock time): answers immediately from the **latest applicable record in the published registry** rather than forcing a clarification round-trip.
  - `display_text` explicitly states `<owner> is the latest recorded owner of <service> in the published registry` with the effective interval rendered via `readable_utc_12h` (e.g. `from 3:00 a.m. UTC on 1 March 2026`, open-ended end; sentinel `9999-12-31...` omitted, and never rendered as a fake date), and explicitly warns this is `"not ownership at an unspecified historical incident time and not an independently verified real-world organizational fact"`.
  - `citations` is `REG-CHECKOUT@v2#owner_row` on canonical base (`Team Green`), and `relevant_times` does **not** contain an inferred `event_time`. For explicit `"current owner"` / `"who owns"` phrasings, `text` retains the exact eval strings (`Team Green is the current owner of checkout (latest authoritative record).` for C05; `Checkout owner is Team Green (current authoritative registry record).` for C44); other generic phrasings get a matching latest-record `text`.
- **Historical / incident-specific ownership still clarifies `event_time`:** `_ownership_needs_historical_time(q)` returns `True` for incident IDs (`INC-104`), explicit incident/outage/failure/during/when/as-known-at/handover/correction/before/after context, `"then"`, **and explicit or partial clock/date tokens** (e.g. `"02:14"`, `"at 2"`, `YYYY-MM-DD`, month names) — unless `is_latest_accept` or `time_view == "latest_available"` is set. `"Who owned checkout at the incident time?"`, `"Who owned checkout during INC-104?"`, and `"Who owned checkout at 02:14?"` (partial clock without date) all return `CLARIFICATION_NEEDED` with `missing: "event_time"` and never silently substitute latest.
- **Explicit historical and bitemporal answers:** `"Who owned checkout at 2:14 a.m. UTC on 1 March 2026?"` → `Team Blue` (`REG-CHECKOUT@v1#owner_row`); at `3:02`/`3:10` UTC → `Team Green` (`REG-CHECKOUT@v2#owner_row`). `"as known at"` uses `visible_ownership_as_known`/`cutoff` (`as_known_at_utc=2026-03-01T02:20:00Z` at later event time still resolves v1 Blue, not later-published v2). C02/C06/C07 event-time cases pass unchanged in the 53-case eval.
- **Offsetless timestamps and sentinel hygiene:** ISO datetimes without timezone offset (`2026-03-01T02:14`) return `422 invalid_timestamp` (including mid-clarification), while valid `Z` or `±HH:MM` offsets are accepted. Public payloads never expose `9999-12-31T23:59:59Z` (converted to `null` by `_strip_public_cutoff`).

## 9. Security boundaries and non-leakage guarantees

- **Simulated personas are not authentication:** any caller can pass `demo_persona="security_reviewer"` or `"public"`. Never put real confidential data in this system; role selection demonstrates disclosure policy over synthetic records only.
- **Persona normalization (`db_normalize_persona`):** API roles map to disclosure classes `no_discover` (`public`), `discover_only` (`discover_only_engineer`), `on_call`, `security`, plus internal evaluator roles (`incident_commander`, `system_ingest` in tests). Unknown persona strings fail closed in access logic (Phase 1 reconciliation rule).
- **Disclosure levels on restricted records (`_access_gate` / `db_access_decision`):**
  - `no_discover`: returns generic `INSUFFICIENT_EVIDENCE` text with **empty** citations and no source IDs, record counts, restricted stage details, or existence hints. Telemetry logs for `no_discover` also redact stage details.
  - `discover_only` on unreadable content: returns `ACCESS_REQUIRED` with a generic access/verification route (`safe_next_step` tells user to request access through incident commander) and **empty** citations/span text.
  - Readable roles: receive summary plus exact permitted span citation hydrated from `resolved_records`.
- **Conversation & RLS boundaries:** cross-session or cross-persona `GET /conversations/{id}` and `POST /ask` with another session's `conversation_id` return `404 conversation_not_found` (not `403`, avoiding existence confirmation). DB-level RLS enforces `session_token_hash` even if SQL omitted a `WHERE` clause (tested with non-superuser login role in `tests/test_phase2_conversation_rls.py`). Raw session tokens are never stored server-side — only 64-char SHA-256 hex digests (`session_token_hash` CHECK constraint).
- **Evidence immutability & read-only serving:** 12 evidence tables are `SELECT`-only to `incident_desk_reader` and queried inside `REPEATABLE READ READ ONLY`. Source access downgrades are append-only (`0002`) and re-checked on citation hydration/reopen. `import_attempts`, `corpus_revisions`, and `published_revision_pointer` are never writable by the serving role.
- **XSS and DOM safety:** all untrusted text (question text, answers, spans, conversation titles/previews, diagnostics JSON) is rendered with `textContent` or form `.value`, never `innerHTML` or inline `onclick` handlers (verified by static contract tests and Node VM tests).
- **Ingestion trust boundary:** corpus import, migration, publish, withdraw, and correct run **only** via operator CLI (`scripts/phase2_ingest.py`) outside Vercel with private admin credentials. No public import/migrate/fault-injection/execute endpoint exists. Malformed, hash-conflicting, overlapping-unresolved, withdrawn, or malicious-instruction variants quarantine rather than publishing.
- **Signature flags:** `signature_valid` in synthetic corpus metadata is demo metadata indicating signed revocation presence in the scenario, not cryptographic signature verification against a real PKI.

## 10. Fresh verification results and exact metrics (29 December 2026, local)

All commands below were executed on 29 December 2026 on this machine (macOS, Python 3.11 via `.venv`/`uv`, Node `v22.23.2`) on the uncommitted closeout tree based on `c39b749`. PostgreSQL runs used **disposable local clusters/schemas**, never hosted Supabase.

### Commands and exact results

1. **Ruff:**
   `uv run ruff check src tests scripts`
   → `All checks passed!` (exit 0; config `select = ["E4", "E7", "E9", "F"]`).
2. **Corpus manifest checker:**
   `uv run python scripts/check_corpus_manifest.py`
   → `manifest ok: 31 entries verified` (exit 0).
3. **Evaluation definitions checker:**
   `uv run python scripts/check_phase2_eval.py`
   → `ok cases=53 labels=53 scenarios=36 manifest_entries=31 pdf_lines=16` (exit 0; `pdf_lines=16` because local `pdftotext` is present; CI fallback extractor may report 14 with the same required-text assertions passing).
4. **Full pytest suite (run once after all code/test fixes):**
   `env -u INCIDENT_DESK_TEST_DATABASE_URL uv run python -m pytest -q`
   → `168 passed, 1 warning in 16.55s` (`0` failed, `0` skipped).
   **Exact warning text (1 warning total):**
   ```
   .venv/lib/python3.11/site-packages/fastapi/testclient.py:1
     /Users/vaishaligupta/Documents/Portfolio/ai-incident-assistant/.venv/lib/python3.11/site-packages/fastapi/testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
       from starlette.testclient import TestClient as TestClient  # noqa
   ```
5. **53-case DB evaluation report (standalone run with `-s`):**
   `env -u INCIDENT_DESK_TEST_DATABASE_URL uv run python -m pytest -s -q tests/test_phase2_db_ask_eval.py`
   → `3 passed, 1 warning in 3.98s` (same single Starlette warning). Reported metrics:
   - `total: 53`, `outcome_match: 53` (100%), `failing_cases: 0`
   - `expected_claim_matches: 60` / `expected_claims: 60`
   - `exact_text_matches: 60` / `60`
   - `required_citations_found: 59` / `required_citations: 59`
   - `forbidden_citations_found: 0` / `forbidden_citations: 29`
   - `false_assertions: 0`, `missed_abstentions_reviews: 0`, `access_leaks: 0`, `citation_hydration_errors: 0`, `claim_support_failures: 0`
   - `split_totals: {'dev': 30, 'held_out': 23}`
   - Same run's local E8 visibility observation (informational, local process + local DB): `{"import_commit_ms": 5.59, "publish_commit_ms": 4.56, "first_observed_answer_after_publish_commit_ms_upper_bound": 264.91, "revision_before": 1, "revision_after": 2, ...}`. This measures local published-pointer visibility after commit, **not** a hosted freshness SLO and **not** a derived-index watermark test (no serving derived index exists in Phase 2).
6. **Node state/guard smokes (minimal DOM stub in Node `vm`, NOT a real browser):**
   - `node tests/history_guard_smoke.cjs` → `browser session token and legacy-history cleanup PASS` (exit 0).
   - `node tests/history_state_smoke.cjs` → `history state smoke: ALL PASS` (exit 0), **8 scenarios**:
     1. load: restoring indicator, restores only remembered active ID, own row metadata/IDs
     2. load: never falls back to `items[0]`; refresh without remembered active stays new
     3. new-question & refresh: no empty POST, no accidental `items[0]` restore, history preserved
     4. persona switch: synchronous restricted cleanup, stale list/reopen ignored, 404 reopen safe
     5. reopen race: abort + generation guards hold under out-of-order resolution; mismatched persona rejected
     6. per-message diagnostics: own collapsible block per assistant bubble, no latest-metric substitution
     7. live ask: lazy `/ask` persistence, follow-up reuses ID, New question aborts in-flight ask with zero empty POST
     8. claim-level citations: adjacent buttons per claim, dialog metadata, live & reopened parity (new in this closeout)
7. **JavaScript syntax checks (`node --check`, all exit 0):**
   - `node --check tests/browser_chat_smoke.cjs`
   - `node --check tests/history_state_smoke.cjs`
   - Extracted inline `<script>...</script>` from `incident_desk.api.DEMO_HTML` to a temp file → `node --check` passed.

### What is NOT proven by these results

- **Real browser execution is BLOCKED:** `node tests/browser_chat_smoke.cjs` was **not** executed because `playwright` is not installed (`Cannot find module 'playwright'`). Per scope constraints Playwright was not installed. Node `vm` smokes exercise frontend logic against a minimal DOM stub, not layout, CSS, scrolling, native `<dialog>` behavior, or real keyboard/pointer events. Even when run, `browser_chat_smoke.cjs` stubs `/ask` and `/conversations` responses.
- **Label review status:** all 53 objects in `eval/labels/phase2_labels_v1.json` have `reviewed: false` and empty `review_notes` (verified by inspection). The 53/53 and 60/60 results validate authored cases against authored labels — they are **not** evidence of independent human label review, blinded held-out phrasing validity, or general free-text semantic entailment.
- **Deterministic routing scope:** intent routing and claim construction in `db/ask.py` are rule/keyword-based with deterministic temporal/access filters; paraphrases outside covered phrasing families are not guaranteed to classify identically.
- **Test suite includes local HTTP/Uvicorn and disposable-Postgres tests** (`test_phase1_telemetry_dashboard.py`, `test_phase1_spikes_qr.py`, `test_phase2_postgres_ingestion.py`, `test_phase2_conversation_rls.py`, `test_phase2_db_ask_eval.py`, `test_phase2_acceptance_15.py` — including 20 parametrized cases across 13 `test_closeout_*` functions covering all four personas' access gates, reopen parity, clarification non-leakage, ownership latest/historical split, and citation/diagnostics UI contracts).

## 11. Deployment runbook (Preview and Production — steps for an authorized operator)

This closeout performed **no** deployment, push, or remote SQL. Execute the steps below only with explicit owner authorization, using private credentials on the operator machine. Reference: `docs/phase2-public-demo-runbook.md` for account/cost gates and detailed pooler connection rules.

1. **Pre-flight local checks (operator machine, disposable DB):** re-run Section 10 items 1–7 and confirm `git status` shows only intended files. Confirm `scripts/phase2_supabase_reader.sql`, `0004`–`0006`, and eval cases/labels were not weakened.
2. **Apply remote migrations BEFORE deploying code that writes `diagnostics_json`:**
   - With private operator admin URL (direct or port-5432 session pooler) exported locally as `INCIDENT_DESK_DATABASE_URL` in a private shell (never pasted into chat):
     `uv run python scripts/phase2_ingest.py migrate`
   - Uses `schema_migrations` tracking; on a DB already through `0005`, expected output is `{"applied": ["0006_conversation_diagnostics.sql"]}` (empty `applied` if already through `0006`).
   - Check with operator admin `uv run python scripts/phase2_ingest.py status` — confirm `migrations.pending == []` and inspect `published_revision` and `published_member_count` (base publication = 15 members; if restricted note was previously published to Preview, expect 16 — record what `status` actually returns, do not assume).
3. **Verify serving reader role in Supabase SQL Editor (operator, non-secret output):**
   - Run `scripts/phase2_supabase_reader.sql` (idempotent; does not reset password). Verify the trailing checks:
     - 12 evidence rows: `can_select=true, can_insert=false, can_update=false, can_delete=false`
     - `demo_conversations`: `true, true, true, false`; `demo_messages`: `true, true, false, false`
     - `sequence_usable = true`, `prune_usable = true`
     - `reader_select_policies = 12`, `conversation_scoped_policies = 5`, `permissive_policies = 0`.
   - If password not yet set or rotated, set via `psql` `\password incident_desk_reader`. Confirm Supabase **Data API** is disabled for the project.
4. **Configure Vercel environment variables privately (per target environment):**
   - For Preview (and later Production separately — scopes must be checked explicitly, not assumed): `INCIDENT_DESK_DATABASE_URL` = Transaction pooler (port 6543) URL with username `incident_desk_reader.<project-ref>` and percent-encoded password, and `INCIDENT_DESK_EVIDENCE_MODE` = `postgres`.
   - Do not use `postgres`, `service_role`, or `anon`. Never print env values (`vercel env pull` files must not be committed).
5. **Commit, push, and deploy Preview (only with authorization):**
   - Commit closeout changes on `phase2-supabase-preview` and push once; let existing Vercel Git integration build Preview (root `app.py` imports `incident_desk.api:app`).
   - Confirm the actual deployed commit SHA in **Vercel deployment metadata**, not just HTTP status. An unauthenticated `curl` to a Preview deployment URL currently returns `HTTP 302` (`Protected by Vercel Authentication`) because Deployment Protection/SSO is enabled — HTTP 302 proves SSO protection, **not** the deployed SHA, health, or evidence mode.
   - Use an authenticated browser session (or Vercel CLI with existing owner login; do not bypass protection settings) to open the unique Preview URL and verify `GET /health` → `200 {"status": "ok"}` and `POST /ask` → `basis.evidence_mode == "published_postgres_revision"` and integer `basis.revision_id` matching `status` output.
6. **Run the manual browser checklist in Section 12** on that authenticated Preview. Record URL, exact deployed SHA, UTC timestamp, simulated persona, `revision_id`, outcomes, and citation labels.
7. **Production promotion (separate explicit authorization):**
   - Merge `phase2-supabase-preview` to `main` and allow Production deploy. Configure Production-scoped `INCIDENT_DESK_DATABASE_URL` (reader role, pooled) and `INCIDENT_DESK_EVIDENCE_MODE=postgres` explicitly — earlier Vercel metadata inspection showed DB URL/evidence mode keys scoped to Preview only.
   - Make a **fresh unauthenticated public POST** to Production `/ask` and verify `evidence_mode=published_postgres_revision`, `revision_id`, expected claims/citations, non-leakage for `public`, and conversation persistence/RLS.
   - Last recorded Production observation (25 December 2026, not re-tested with a POST today) had `mode: "fixture"`, `source_count: 10`, and no `revision_id` — **Production PostgreSQL gate remains FAIL/OPEN** until a fresh post-deploy public POST proves otherwise.
8. **Rollback plan for serving:** if Preview fails DB checks, fix env/migration order first (do not weaken RLS or switch to admin credentials). If a new corpus publication caused the issue, use operator CLI `withdraw`/`correct` with a new reviewed revision rather than editing published rows in place.

## 12. Manual acceptance checklist (to execute on authenticated Preview after deploy)

None of these boxes are checked by this closeout because interactive authenticated browser access to Preview was not available and Playwright is not installed. Each item must be verified by a human in a real browser and recorded in an acceptance log.

- [ ] **Deployment identity & evidence mode:** authenticated `GET /health` is 200; fresh `/ask` returns `basis.evidence_mode == "published_postgres_revision"` and `basis.revision_id` matching `phase2_ingest.py status`. Reload page after an idle interval and confirm revision stays pinned (deterministic deployment persistence check; arbitrary idle wait is not a cold-start proof).
- [ ] **Runbook clarification without empty history:** ask `What does the timeout runbook recommend?` → clarifies service; reply `checkout` → answers original runbook question with `RB-CHECKOUT-TIMEOUT@v3#diagnostics`. Confirm both turns render once in one thread, sidebar has one row with correct preview/message count, and reopening restores both turns.
- [ ] **Non-leaking rollback clarification flow:** ask `Can I roll back?` → asks incident ID with service/time alternative, shows **no** incident IDs you didn't type, no record count, and no approval status. Reply `No idea` → natural acknowledgment with a **different** single question (no verbatim repeat, no "provide the missing detail", no "start a new question"). Reply `checkout` (if service not yet known) → narrowed question; reply `INC-104` → asks action time; reply `2026-03-01T02:50:00Z` → cited grant `APR-INC104-ROLLBACK@v1#grant` wording, no claim that rollback executed. Also test `What is INC-104 rollback status at 2026-03-01T03:10:00Z?` → not authorized after 02:55 revocation (`APR-INC104-ROLLBACK-REV@v1#revocation`), `safe_next_step` starts with `"Do not execute rollback."`. Confirm all turns persist in **one** sidebar conversation and reopen identically.
- [ ] **Rollback access boundaries:** repeat rollback queries as `public` and `discover_only_engineer` → no `APR-*`/`INC-104` grant or revocation source leakage beyond what policy permits for those personas (`public` generic non-leaking outcome with zero citations).
- [ ] **Ownership latest default vs historical clarification:** in a fresh New question ask `Who owned checkout?` → answers latest published registry owner (`Team Green`, `REG-CHECKOUT@v2#owner_row`) with explicit latest-record caveat and readable effective start `3:00 a.m. UTC on 1 March 2026`, **no** `9999-12-31` anywhere, and no clarification prompt. Ask `Who owned checkout during INC-104?` → asks UTC event time (does not silently use latest). Ask `Who owned checkout at 02:14?` (partial clock, no date) → asks for full UTC date/time. Ask `Who owned checkout at 2:14 a.m. UTC on 1 March 2026?` → `Team Blue` with `REG-CHECKOUT@v1#owner_row`; then `Who owned it at 3:02 a.m. UTC on 1 March 2026?` → `Team Green`.
- [ ] **As-known / bitemporal and mixed times:** ask `Who owned checkout at 2:14 a.m. UTC on 1 March 2026 as known at 3:00 a.m. UTC on 1 March 2026?` and verify basis time view. Ask C52 mixed question `What failed at checkout at 2:14 a.m. UTC, who owned it, and may I roll back INC-104 at 3:10 a.m. UTC on 1 March 2026?` → three claims (`impact_scope_observed`, `ownership_at_time` Blue, `rollback_authorization` not authorized), each with its own adjacent citation button(s). Confirm offsetless `2026-03-01T02:14` yields friendly 422 handling without creating an empty conversation row.
- [ ] **Claim-level citation buttons and impact note (dependencies):** as `on_call_engineer` ask `What dependencies could be affected by the checkout incident?` → **5 separate claim blocks**, each with its **own adjacent citation button** opening a dialog whose `Source`, `Version`, `Span`, `Published revision`, exact `span_text` excerpt, and `Locator` (`row:1`, `row:2`, `row:3`, `row:5`, `row:6` as applicable) match that single edge. The impact disclaimer appears **once** below the claims (`.impact-note`) and also persists once on reopen. Verify C25 (`Which services does checkout depend on?`) and C26 (`What upstream systems should we check for checkout?`) still return their single exact strings. As `public` and `discover_only_engineer`, confirm non-leaking outcome with zero `DEP-*` buttons. Reopen the saved `on_call_engineer` conversation and confirm each claim block still has its adjacent button and the note appears once.
- [ ] **Restricted note & persona cleanup:** on the same published revision ask `Summarize the restricted security note for INC-104` (valid on revision containing the restricted note, e.g. revision 2 with 16 members — verify with `status` first) as `public` (generic, no existence hint, no citation), `on_call_engineer` (access route only, no excerpt), and `security_reviewer` (`NOTE-INC104-RESTRICTED@v1#summary` exact permitted span). Open reviewer citation dialog, switch persona to `public`: old bubbles, citation buttons, open dialog, and per-message diagnostics clear **immediately**; reviewer conversation never appears in public's sidebar; direct reopen of reviewer conversation ID under public returns 404. Reopen in `security_reviewer` and confirm messages, `claims_json`-based citation buttons, completeness note, and per-message diagnostics restore cleanly. Repeat in a second browser profile (different session token) → list excludes first profile's conversations and reopen returns 404.
- [ ] **History list, lazy creation, refresh, and races:** ask identical first questions in two New question threads → two distinct rows keyed by their own `data-conversation-id`, non-deduplicated titles, own previews/message counts. Click **New question**, reload without sending, and switch persona without sending → `POST /conversations` is **never** sent by UI and no new sidebar row appears. Open an older non-top conversation B, reload → B restores (not `items[0]`). Start New question, reload without sending → clean new screen, nothing auto-selected. Start a slow reopen or ask, then switch persona or click New question before it finishes → no late bubbles/citations/dialogs appear.
- [ ] **Per-message diagnostics vs aggregate metrics and `no_discover` redaction:** ask two different questions in one thread and reopen. Each assistant bubble has its own collapsed-by-default `<details>` `Answer diagnostics (this response only)` showing **that response's** `request_id`, `duration_ms`, `revision_id`, `outcome`, `evidence_mode`, and sanitized `stages` (and for legacy rows with empty stored `diagnostics`, `request_id: null`, `duration_ms: null`, `stages: []` plus the explicit note `Stored per-request diagnostics were not recorded for this message; only its saved answer basis is shown.`) — never the latest turn's metrics. Dashboard metric box (`/dashboard` and collapsible summary on page) remains labeled aggregate counters for this server instance and persona. For `public` (`no_discover`), stored/reopened diagnostics contain only redacted stage details and no restricted text.
- [ ] **Layout, keyboard, and offline/503 behavior:** desktop and mobile widths (320–390px and ≥1024px) keep composer visible with scrollable message region; Enter sends and Shift+Enter inserts newline; long citation spans scroll inside modal. Temporarily point a local non-Preview instance at an unreachable DB URL (or stop local Postgres) to confirm `/ask` returns `503` with clear UI error and zero persisted rows.

## 13. Observability, telemetry, and diagnostics behavior

- **Structured server logs (`api._log_event` via logger `incident_desk.structured`):** emits one JSON line per completed `/ask` with sorted keys `ts` (`"structured"`), `request_id`, `outcome` (also `"INVALID_INPUT"` on `422` and `"UNAVAILABLE"` on `503`), `http_status`, `duration_ms`, `persona` (normalized DB role when DB-backed, fixture role otherwise), and `stages` (only `{stage, status}` pairs).
  - **Never logs:** raw question text, credentials, connection strings, session tokens, or hidden source details. For `no_discover`, stage `detail` is omitted from logs as well.
  - Response header/field correlation is via `request_id` in payload, `diagnostics.request_id`, `telemetry` records, and stored `diagnostics_json`.
- **Process-local `TelemetryStore` (`/metrics` and `/dashboard`):** in-memory per-process counters and timings (`snapshot(persona=...)`) recorded via `telemetry.record({...})` on `/ask` outcomes. Scoped by normalized persona (same visibility policy as answers; `no_discover` filtered). Explicitly labeled in UI as `Aggregate demo metrics (this server instance, selected persona - not per-answer)`. **Limitation:** serverless/multi-instance processes do not share this in-memory store, so hosted `/metrics` is per-instance volatile state, not durable cross-instance analytics.
- **Per-answer persisted diagnostics (`diagnostics_json` from `0006`):**
  - Before storage, `_request_diagnostics_for_storage(payload)` copies response `diagnostics` and adds `revision_id` (int) and `evidence_mode` (str) from `basis` when present, plus `outcome`.
  - On read (`conversations._safe_diagnostics`), diagnostics pass an **allowlist sanitizer** (`request_id`, `duration_ms`, `revision_id`, `evidence_mode`, `outcome`, `access`, `visibility_note`, and `stages` limited to safe stage keys/fields plus allowlisted `detail` keys — `_SAFE_STAGE_DETAIL_KEYS` filtered to primitive values).
  - UI (`appendMessageDiagnostics` / `messageDiagnosticsObject`) renders each assistant bubble's own collapsed `<details class="answer-diagnostics">` with summary `Answer diagnostics (this response only)` containing JSON from `messageDiagnosticsObject(msg)` (`scope: 'per_answer_request'`, `message_seq`, `request_id`, `duration_ms`, `revision_id`, `stages`, `visibility_note`, optional `access`/`evidence_mode`, plus optional `note`). Live bubbles pass `{diagnostics: data.diagnostics || {}, basis: basis}` for that specific response; reopened bubbles pass their stored `msg`. If stored diagnostics are empty (e.g. legacy rows), it emits `request_id: null`, `duration_ms: null`, `stages: []` (falling back only to that same message's `basis.revision_id` for `revision_id`) plus `note: 'Stored per-request diagnostics were not recorded for this message; only its saved answer basis is shown.'` — never borrowing another message's metrics.
  - Compact styling (`.answer-diagnostics{margin-top:8px;font-size:12px...}` with bounded `pre` max-height) keeps diagnostics subordinate to the answer; claims render primarily as natural-language paragraphs with claim-adjacent citation buttons rather than technical panels.
- **Clarification presentation (Section 5 audit):** verified `render` deduplicates `safe_next_step` and `unresolved[].reason` against already-rendered `claimTexts`, so `unknown_reply` payloads (which place `message` in `claims[0]`, `unresolved[0].reason`, and `safe_next_step` for API/test compatibility) render **once** in the browser. `unresolved` items not represented as claims or `safe_next_step` render under a `To finish your question:` list (`h3` + `ul`), with `safe_next_step` shown only if not already displayed and `not data.complete`. `/ask` persistence builds `assistant_content` by joining unique non-empty `display_text`/`text` pieces (or `unresolved` reasons if no claims), `basis.impact_note`, and `safe_next_step` (only when `complete` is false and not already present) so reopened messages contain no duplicate text.

## 14. Known limitations, blockers, and explicit non-claims

1. **Preview deployment & SSO (observed 29 December 2026):** unauthenticated read-only `curl` to owner-supplied Preview URL `https://incident-evidence-desk-2evql20uu.vercel.app/` and `/health` returned **HTTP 302** (`Protected by Vercel Authentication`, body instructing `vercel curl` / authorized Vercel MCP). Therefore:
   - The SHA currently deployed at that URL is **unverified** in this closeout.
   - Its `evidence_mode`, `revision_id`, `0006` migration state, and interactive UI behavior are **unverified** in this closeout.
   - Older Preview URLs (`jkeiafjk0`, `qcfj2ycro`, `ed80tvwyk`) are historical and also SSO-protected.
2. **Remote Supabase migration/grant state:** `0006` remote application is **not verified**; reader SQL script was **not** executed remotely in this closeout. Remote verification requires operator account access (not performed here).
3. **Production public gate:** last recorded Production `/ask` observation on 25 December 2026 returned fixture basis (`mode: "fixture"`, `source_count: 10`, no `revision_id`). Production env scopes and grants were not inspected privately here and no new Production POST was made; Production PostgreSQL mode is **not verified and remains FAIL on last recorded evidence**.
4. **Playwright / real browser:** not installed (`Cannot find module 'playwright'`); `tests/browser_chat_smoke.cjs` passes `node --check` only. Layout, focus, native `<dialog>`, scrolling, and real race timing remain **unverified in a browser**.
5. **Label independence & retrieval semantics:** `reviewed: false` on all 53 labels; C53 was moved from held-out to dev when its wording guided the routing fix; held-out 23 cases are author-labelled. Rule-based intent parsing is not a general semantic retriever; no derived index exists, so E8 index-watermark and stale-index rebuild gates are **out of Phase 2 scope**.
6. **Synthetic access model & security caveats:** simulated personas and browser `localStorage` tokens provide no real authentication or cross-device security. Anyone able to reach a non-SSO endpoint can claim any persona. Synthetic `signature_valid` is metadata, not cryptographic verification.
7. **Operational limits:** Vercel Hobby / Supabase Free plan eligibility, actual account billing state, Supabase Free inactivity pausing, cold-start latency under real load, pooler connection ceiling behavior, and function memory/duration limits on hosted traffic are **unverified** here. In-memory `TelemetryStore` counters are per-instance and reset on restart. Seven-day conversation retention depends on opportunistic pruning calls (not a scheduled cron guarantee).
8. **Dependency warning noise:** Starlette `TestClient` emits `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` — test-only deprecation from installed Starlette/FastAPI versions, not a product runtime failure. No new dependencies were added to resolve it.

## 15. Final Phase 2 acceptance summary

**Category definitions (used verbatim in the Status column):**
- **Verified** — directly executed and observed locally (disposable local PostgreSQL / local static or Node VM checks) on this closeout tree, or read-only remote HTTP status observed as stated; scope of verification is stated per row.
- **Implemented but not verified** — code/migrations/tests exist in the repository and pass local checks, but the specific hosted/browser/independent-review observation has not been executed.
- **Open** — known gap, failing last-recorded gate, or required operator action/decision still outstanding for Phase 2 completion in a hosted setting.
- **Deferred to a later phase** — explicitly outside Phase 2 scope by master plan / D-10 / Phase 3+ scope boundaries.

| # | Area / requirement | Evidence and observed result (date/scope) | Status |
| --- | --- | --- | --- |
| 1 | Static lint, corpus manifest, eval definition integrity | 29 Dec 2026: Ruff `All checks passed!`; manifest `31 entries verified`; eval checker `ok cases=53 labels=53 scenarios=36 manifest_entries=31 pdf_lines=16` | **Verified** |
| 2 | Python test suite on disposable local PostgreSQL (ingestion, DB `/ask`, RLS, acceptance, UI contracts, telemetry, spikes) | 29 Dec 2026: `env -u INCIDENT_DESK_TEST_DATABASE_URL uv run python -m pytest -q` → `168 passed, 1 warning in 16.55s` (only warning: Starlette `httpx` deprecation) | **Verified** |
| 3 | 53-case DB evaluation against authored labels | 29 Dec 2026: 53/53 outcomes, 60/60 expected claims, 60/60 exact texts, 59/59 required citations, 0/29 forbidden citations, 0 false assertions, 0 missed abstentions/reviews, 0 access leaks, 0 hydration errors, 0 claim-support failures (dev 30 / held-out 23) | **Verified** |
| 4 | Non-leaking rollback clarification, non-repeating unknown replies, single-conversation persistence, access boundaries, approval ≠ execution | Implemented in `db/ask.py` + `api.py`; covered by rewritten tests and new `test_closeout_rollback_*` tests passing in the 168-test local run; exact grant/revocation citations verified locally | **Verified** (local) |
| 5 | Generic ownership latest-record default with caveat + historical/partial-clock `event_time` clarification + bitemporal preservation | Implemented in `db/ask.py`; new `test_closeout_*ownership*` tests and all 53 eval cases pass locally (`REG-CHECKOUT@v2#owner_row` latest with caveat, v1 Blue at 02:14, as-known cutoff, `02:14` partial clock clarified) | **Verified** (local) |
| 6 | Individual dependency impact claims, per-claim citations, single impact note, C25/C26 verbatim preservation | 5 individual claims with 1 citation each + `basis.impact_note` rendered once; C25/C26 exact text matches in eval; local tests and Node VM citation adjacency scenario pass | **Verified** (local & Node VM) |
| 7 | Database migrations `0001`–`0006` and migration runner locking/tracking | All 6 SQL files exist; `apply_migrations` advisory lock `913072115` and `schema_migrations` verified by local PostgreSQL tests applying `0001`–`0006` cleanly; `0005`/`0006` files unchanged this closeout | **Verified** (local) |
| 8 | Remote Supabase `0006_conversation_diagnostics.sql` application | Not executed or queried on Supabase in this closeout; runbook and expected `applied` output documented in Sections 3 and 11 | **Open** |
| 9 | Serving reader role grants & RLS policies | `scripts/phase2_supabase_reader.sql` and `tests/test_phase2_conversation_rls.py` verified locally (12 `SELECT`-only evidence tables, `demo_messages` `SELECT, INSERT` no `UPDATE`/`DELETE`, 5 session-hash policies, 0 permissive policies, non-superuser cross-session denial, 7-day prune). Hosted re-verification not run this closeout | **Verified** (local DB); **Implemented but not verified** (hosted grants) |
| 10 | Conversation lazy atomic persistence, non-empty list filtering, RLS + persona isolation, `claims_json`/`diagnostics_json` persistence & sanitizer | Covered in passing local DB tests (`test_phase2_acceptance_15.py`, `test_phase2_conversation_rls.py`) and Node `vm` history/reopen/diagnostics scenarios (8/8 scenarios PASS) | **Verified** (local DB & Node VM) |
| 11 | Per-message collapsible diagnostics and clarification non-duplication in UI | Present in `DEMO_HTML` (`Answer diagnostics (this response only)`, `claimTexts` dedupe, `unresolvedItems` filter); verified by HTML string guards, Node VM diagnostics scenario, and local persistence tests | **Verified** (local & Node VM); **Implemented but not verified** (real browser layout) |
| 12 | Frontend session token hygiene, race guards, remembered-only restore, local-only New question | `node tests/history_guard_smoke.cjs` PASS and `node tests/history_state_smoke.cjs` ALL PASS (8 scenarios); `node --check` passes on inline script and smoke scripts | **Verified** (Node VM only) |
| 13 | Real-browser layout, keyboard, modal, scrolling, interactive history/refresh/races | `tests/browser_chat_smoke.cjs` passes `node --check`; execution BLOCKED (`Cannot find module 'playwright'`; intentionally not installed) | **Implemented but not verified** |
| 14 | Preview deployment running this closeout code with `0006` and DB-pinned revision | User-supplied Preview URL returned HTTP 302 to Vercel SSO on 29 Dec 2026; deployed SHA, `0006` status, and `/ask` revision unverified; closeout code is uncommitted/unpushed | **Open** |
| 15 | Production public `/ask` on published PostgreSQL revision with read-only reader role | Last recorded observation (25 Dec 2026) had `mode: "fixture"`, `source_count: 10`, no `revision_id`; no new Production POST or env-scope check made | **Open** |
| 16 | Independent human label review and blinded held-out validity | All 53 labels inspected have `reviewed: false` and empty `review_notes`; C53 in dev due to routing-guided phrasing | **Open** |
| 17 | Hosted E4 public persistence across restart/cold start, E5/E6 account eligibility & real provider quota, hosted load/RAM/cold-start SLOs | Partially observed on protected Preview on 25 Dec (revision 2 API answers for then-deployed SHA); current closeout SHA, restart persistence, real quota account eligibility, and load/RAM envelopes unverified | **Open** |
| 18 | Derived serving index watermarks, stale-index rebuild/E8 index parity | `/ask` has no derived serving index; local E8 check only measured published-pointer visibility (`first_observed_answer_after_publish_commit_ms_upper_bound` 264.91 ms local) | **Deferred to a later phase** |
| 19 | Vector/semantic retrieval, reranking, multi-agent orchestration, production auth/RBAC, bounded LFU cache | Explicitly outside Phase 2 scope; LFU is Phase 8 (D-10), retrieval/index work belongs to Phase 3+, real authentication not in synthetic demo scope | **Deferred to a later phase** |
