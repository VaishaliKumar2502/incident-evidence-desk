# Public demo preparation — verify each claim against its deployed environment

The intended public path is one FastAPI application on Vercel and one persistent PostgreSQL database. The app is read-only; the ingestion CLI runs separately from a trusted operator machine. No public import, migration, fault-injection, or approval endpoint is exposed. This document is a preparation checklist, not evidence of a live deployment.

## Account and cost gate

Verify the actual Vercel account is on Hobby and the Supabase organization/project is on Free, without a trial or paid add-on. Vercel Hobby has included usage; Supabase Free currently includes two active projects and 500 MB per project, but may pause after about a week of low activity. These public statements do not establish the user's account status. Do not enable a paid plan, trial, IPv4 add-on, or AI Gateway credit purchase.

Sources: https://vercel.com/docs/plans/hobby ; https://supabase.com/pricing ; https://supabase.com/docs/guides/platform/free-project-pausing ; https://supabase.com/docs/guides/database/connecting-to-postgres ; https://supabase.com/docs/guides/api/securing-your-api

## Separate admin and serving credentials

1. Create a dedicated Supabase Free project for this synthetic demo. Because the app uses direct PostgreSQL connections and never calls Supabase REST/GraphQL, turn **Enable Data API** off under Integrations > Data API before ingestion. New tables in `public` may otherwise be exposed by the Data API. Do not reuse a project with another app that needs its Data API.
2. In Supabase **Connect**, copy the direct admin URL for migrations and imports; if the operator Mac cannot reach IPv6, use the **Session pooler** URL (port 5432) as the operator connection after checking it supports the migration SQL. Keep it private. Run `uv run python scripts/phase2_ingest.py migrate`, `publish --bundle base --scenario canonical_base`, and `status` outside Vercel. Verify 15 accepted base source versions and both checkout ownership intervals. Do not point destructive test setup at this database.
3. Run `scripts/phase2_supabase_reader.sql` in Supabase SQL Editor after ingestion. It creates a passwordless login role, grants only needed table reads, and installs role-specific `SELECT` policies on the 12 evidence tables when Supabase has enabled row-level security (RLS). Without those policies, a permitted `SELECT` can return zero rows even though the admin sees revision 1. The verification queries should show 12 table rows with `can_select=true` and `can_write=false`, and `reader_select_policies=12`. The script is safe to rerun after this correction and does not reset the existing password. Set its password privately using `psql`'s `\password incident_desk_reader` while connected as the admin via the session pooler; do not put the password in SQL Editor, Git, shell history, or chat. Use the **Transaction pooler** URL (port 6543) for Vercel, replacing the username with `incident_desk_reader.<project-ref>` and the password with this role's password; copy the actual host from Supabase Connect and percent-encode reserved password characters. Do not use `postgres`, `anon`, or `service_role` as the public app's DB identity. The Python driver disables automatic prepared statements for this transaction pooler. Avoid a long-lived application-side connection pool in a serverless function.
4. Set Vercel project environment variables privately: `INCIDENT_DESK_DATABASE_URL` to that pooled read-only URL and `INCIDENT_DESK_EVIDENCE_MODE=postgres`. Never commit connection strings or paste them into a public issue or chat. The root `app.py` is Vercel's entrypoint and imports the application from `src/incident_desk/api.py`; verify the deployed build and request path.
5. Deploy a preview, inspect the Vercel build/runtime logs, and request `/health` and `/ask`. If the database URL is missing, `/ask` must return `503 UNAVAILABLE`, never Phase 1 fixture answers. Keep the public project read-only and synthetic.

Vercel's Python runtime loads FastAPI as one function from the root `app.py`; it supports `pyproject.toml` dependencies. Database migrations and corpus ingestion must not execute in request startup. Supabase's direct connection may require IPv6; its shared session pooler is the IPv4 operator fallback, while transaction pooler is for serverless serving. Verify TLS and connection limits in the actual account before public traffic.

## Public acceptance log to fill after deployment

Record the actual URL, UTC test time, Git SHA, published corpus revision ID, role, status, latency, and exact citation labels/excerpts for:

- Checkout owner at 02:14 UTC: Team Blue, registry v1; at 03:02/03:10: Team Green, registry v2.
- The labeled C52 mixed INC-104 question: observed checkout symptoms, Team Blue at 02:14, rollback not authorized at 03:10 with a readable revocation citation; each material claim has its own supporting span. Keep event and action times separate.
- Restricted-record behavior is tested by the isolated `restricted` evaluation scenario (C33/C34/C46). The published canonical base has no restricted note, so a hosted generic answer for every persona does not validate this policy. Demo personas are simulated and can be supplied by any caller; never put real secrets in that scenario or describe it as authentication.
- After a fresh Preview deployment, request `/ask` and verify it still cites the previously published PostgreSQL revision. This is a deterministic deployment/persistence check. An arbitrary idle wait does not prove a cold start and is not an exit gate.
- A controlled new publication is visible only after acceptance; measure ingestion, publication, and first observed served revision separately. The current serving path has no derived index; stale-index watermark testing belongs with the index implementation in Phase 3. Never claim that gate passed in Phase 2.

If the account cannot provide a free persistent database and public Function under the user's constraints, keep local PostgreSQL and CI results as verified evidence and label hosted gates blocked.
