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

DO $$
BEGIN
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO incident_desk_reader', current_schema());
END
$$;
GRANT CONNECT ON DATABASE postgres TO incident_desk_reader;

-- The 12 evidence tables are SELECT-only for this role. Conversation rows are
-- scoped by a transaction-local session hash set by the app via set_config();
-- RLS enforces that scope even if a query omits the application-level filter.
-- Direct DELETE is not granted on either table; expiry is performed only by
-- the SECURITY DEFINER function with a fixed seven-day cutoff.
GRANT SELECT, INSERT, UPDATE ON TABLE demo_conversations TO incident_desk_reader;
GRANT SELECT, INSERT ON TABLE demo_messages TO incident_desk_reader;
GRANT USAGE, SELECT ON SEQUENCE demo_messages_message_id_seq TO incident_desk_reader;
GRANT EXECUTE ON FUNCTION prune_expired_conversations(interval) TO incident_desk_reader;

GRANT SELECT ON TABLE
    source_versions,
    source_spans,
    ownership_records,
    alert_records,
    approval_grants,
    approval_revocations,
    roster_records,
    dependency_edges,
    source_access_events,
    corpus_revisions,
    corpus_revision_members,
    published_revision_pointer
TO incident_desk_reader;
-- Evidence reads use a REPEATABLE READ READ ONLY transaction in the app and
-- SELECT-only grants on all 12 evidence tables. Role-level read-only is off
-- only so conversation rows can be written; re-running this script corrects
-- deployments that previously set it.
ALTER ROLE incident_desk_reader SET default_transaction_read_only = off;

-- Supabase may enable RLS on newly created public tables. A table grant does
-- not make its rows visible under RLS. These policies apply ONLY to the
-- server-side database login; they do not grant anon/authenticated API users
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
            WHERE schemaname = current_schema() AND tablename = evidence_table
              AND policyname = 'incident_desk_reader_select'
        ) THEN
            EXECUTE format(
                'CREATE POLICY incident_desk_reader_select ON %I FOR SELECT TO incident_desk_reader USING (true)',
                evidence_table
            );
        END IF;
    END LOOP;

    EXECUTE 'DROP POLICY IF EXISTS incident_desk_reader_conversation ON demo_conversations';
    EXECUTE 'DROP POLICY IF EXISTS incident_desk_reader_conversation ON demo_messages';

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = current_schema() AND tablename = 'demo_conversations'
          AND policyname = 'incident_desk_reader_conversation_select'
    ) THEN
        EXECUTE 'CREATE POLICY incident_desk_reader_conversation_select ON demo_conversations '
             || 'FOR SELECT TO incident_desk_reader '
             || 'USING (session_token_hash = current_setting(''app.session_token_hash'', true))';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = current_schema() AND tablename = 'demo_conversations'
          AND policyname = 'incident_desk_reader_conversation_insert'
    ) THEN
        EXECUTE 'CREATE POLICY incident_desk_reader_conversation_insert ON demo_conversations '
             || 'FOR INSERT TO incident_desk_reader '
             || 'WITH CHECK (session_token_hash = current_setting(''app.session_token_hash'', true))';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = current_schema() AND tablename = 'demo_conversations'
          AND policyname = 'incident_desk_reader_conversation_update'
    ) THEN
        EXECUTE 'CREATE POLICY incident_desk_reader_conversation_update ON demo_conversations '
             || 'FOR UPDATE TO incident_desk_reader '
             || 'USING (session_token_hash = current_setting(''app.session_token_hash'', true)) '
             || 'WITH CHECK (session_token_hash = current_setting(''app.session_token_hash'', true))';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = current_schema() AND tablename = 'demo_messages'
          AND policyname = 'incident_desk_reader_conversation_select'
    ) THEN
        EXECUTE 'CREATE POLICY incident_desk_reader_conversation_select ON demo_messages '
             || 'FOR SELECT TO incident_desk_reader '
             || 'USING (session_token_hash = current_setting(''app.session_token_hash'', true))';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = current_schema() AND tablename = 'demo_messages'
          AND policyname = 'incident_desk_reader_conversation_insert'
    ) THEN
        EXECUTE 'CREATE POLICY incident_desk_reader_conversation_insert ON demo_messages '
             || 'FOR INSERT TO incident_desk_reader '
             || 'WITH CHECK (session_token_hash = current_setting(''app.session_token_hash'', true))';
    END IF;
END
$$;

SELECT tablename,
       has_table_privilege('incident_desk_reader', tablename, 'SELECT') AS can_select,
       has_table_privilege('incident_desk_reader', tablename, 'INSERT') AS can_insert,
       has_table_privilege('incident_desk_reader', tablename, 'UPDATE') AS can_update,
       has_table_privilege('incident_desk_reader', tablename, 'DELETE') AS can_delete
FROM pg_tables
WHERE schemaname = current_schema()
  AND tablename IN ('source_versions', 'source_spans', 'ownership_records',
                    'alert_records', 'approval_grants', 'approval_revocations',
                    'roster_records', 'dependency_edges', 'source_access_events',
                    'corpus_revisions', 'corpus_revision_members',
                    'published_revision_pointer')
ORDER BY tablename;

SELECT tablename,
       has_table_privilege('incident_desk_reader', tablename, 'SELECT') AS can_select,
       has_table_privilege('incident_desk_reader', tablename, 'INSERT') AS can_insert,
       has_table_privilege('incident_desk_reader', tablename, 'UPDATE') AS can_update,
       has_table_privilege('incident_desk_reader', tablename, 'DELETE') AS can_delete
FROM pg_tables
WHERE schemaname = current_schema()
  AND tablename IN ('demo_conversations', 'demo_messages')
ORDER BY tablename;

SELECT has_sequence_privilege('incident_desk_reader', 'demo_messages_message_id_seq', 'USAGE, SELECT') AS sequence_usable;
SELECT has_function_privilege('incident_desk_reader', 'prune_expired_conversations(interval)', 'EXECUTE') AS prune_usable;

SELECT count(*) AS reader_select_policies
FROM pg_policies
WHERE schemaname = current_schema()
  AND tablename IN ('source_versions', 'source_spans', 'ownership_records',
                    'alert_records', 'approval_grants', 'approval_revocations',
                    'roster_records', 'dependency_edges', 'source_access_events',
                    'corpus_revisions', 'corpus_revision_members',
                    'published_revision_pointer')
  AND policyname = 'incident_desk_reader_select'
  AND cmd = 'SELECT'
  AND roles = ARRAY['incident_desk_reader']::name[];

SELECT count(*) AS conversation_scoped_policies,
       count(*) FILTER (WHERE policyname = 'incident_desk_reader_conversation') AS permissive_policies
FROM pg_policies
WHERE schemaname = current_schema()
  AND tablename IN ('demo_conversations', 'demo_messages')
  AND roles = ARRAY['incident_desk_reader']::name[]
  AND policyname LIKE 'incident_desk_reader_conversation%';
