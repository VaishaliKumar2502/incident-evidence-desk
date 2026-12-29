-- Anonymous, browser-scoped demo conversations. Evidence tables remain
-- read-only to the serving role; only these two tables accept writes.
CREATE TABLE IF NOT EXISTS demo_conversations (
    conversation_id UUID PRIMARY KEY,
    session_token_hash TEXT NOT NULL CHECK (length(session_token_hash) = 64),
    persona TEXT NOT NULL,
    context_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    pending_question TEXT,
    pending_missing TEXT,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (conversation_id, session_token_hash)
);
CREATE INDEX IF NOT EXISTS idx_demo_conversations_session
    ON demo_conversations(session_token_hash, updated_at_utc DESC);

CREATE TABLE IF NOT EXISTS demo_messages (
    message_id BIGSERIAL PRIMARY KEY,
    conversation_id UUID NOT NULL,
    session_token_hash TEXT NOT NULL CHECK (length(session_token_hash) = 64),
    seq INTEGER NOT NULL CHECK (seq > 0),
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    citations_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    outcome TEXT,
    complete BOOLEAN,
    basis_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (conversation_id, seq),
    FOREIGN KEY (conversation_id, session_token_hash)
        REFERENCES demo_conversations(conversation_id, session_token_hash)
        ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_demo_messages_session
    ON demo_messages(session_token_hash, conversation_id, seq);

ALTER TABLE demo_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE demo_messages ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE target_schema name := current_schema();
BEGIN
    EXECUTE format(
        $fn$
        CREATE OR REPLACE FUNCTION %I.prune_expired_conversations(p_interval interval DEFAULT interval '7 days')
        RETURNS void
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $body$
            DELETE FROM %I.demo_conversations WHERE updated_at_utc < now() - p_interval;
        $body$
        $fn$,
        target_schema,
        target_schema
    );
    EXECUTE format('REVOKE ALL ON FUNCTION %I.prune_expired_conversations(interval) FROM PUBLIC', target_schema);
END
$$;
