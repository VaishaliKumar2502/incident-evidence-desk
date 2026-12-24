-- Run once in the dedicated Supabase project's SQL Editor AFTER migrations
-- and base corpus publication. Do not put a password in this file.
-- Set the role password privately with psql's \password command afterward.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'incident_desk_reader') THEN
        CREATE ROLE incident_desk_reader LOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO incident_desk_reader;
GRANT CONNECT ON DATABASE postgres TO incident_desk_reader;
GRANT SELECT ON TABLE
    public.source_versions,
    public.source_spans,
    public.ownership_records,
    public.alert_records,
    public.approval_grants,
    public.approval_revocations,
    public.roster_records,
    public.dependency_edges,
    public.source_access_events,
    public.corpus_revisions,
    public.corpus_revision_members,
    public.published_revision_pointer
TO incident_desk_reader;
ALTER ROLE incident_desk_reader SET default_transaction_read_only = on;

-- Supabase may enable RLS on newly created public tables. A table grant does
-- not make its rows visible under RLS. This policy applies ONLY to the
-- server-side database login; it does not grant anon/authenticated API users
-- access. The FastAPI resolver still applies the simulated persona policy.
DO $$
DECLARE evidence_table text;
BEGIN
    FOREACH evidence_table IN ARRAY ARRAY[
        'source_versions', 'source_spans', 'ownership_records', 'alert_records',
        'approval_grants', 'approval_revocations', 'roster_records',
        'dependency_edges', 'source_access_events', 'corpus_revisions',
        'corpus_revision_members', 'published_revision_pointer'
    ] LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'public' AND tablename = evidence_table
              AND policyname = 'incident_desk_reader_select'
        ) THEN
            EXECUTE format(
                'CREATE POLICY incident_desk_reader_select ON public.%I FOR SELECT TO incident_desk_reader USING (true)',
                evidence_table
            );
        END IF;
    END LOOP;
END
$$;

-- Verify the app role can select, but has no insert/update/delete grant.
SELECT tablename,
       has_table_privilege('incident_desk_reader', 'public.' || tablename, 'SELECT') AS can_select,
       has_table_privilege('incident_desk_reader', 'public.' || tablename, 'INSERT,UPDATE,DELETE') AS can_write
FROM pg_tables
WHERE schemaname = 'public'
  AND tablename IN ('source_versions', 'source_spans', 'ownership_records',
                    'alert_records', 'approval_grants', 'approval_revocations',
                    'roster_records', 'dependency_edges', 'source_access_events',
                    'corpus_revisions', 'corpus_revision_members',
                    'published_revision_pointer')
ORDER BY tablename;

SELECT count(*) AS reader_select_policies
FROM pg_policies
WHERE schemaname = 'public'
  AND policyname = 'incident_desk_reader_select'
  AND cmd = 'SELECT'
  AND roles = ARRAY['incident_desk_reader']::name[];
