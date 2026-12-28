-- Additive: persist safe per-answer diagnostics alongside each assistant message.
-- Table-level SELECT/INSERT grants and existing RLS policies cover the new column.
ALTER TABLE demo_messages
    ADD COLUMN IF NOT EXISTS diagnostics_json JSONB NOT NULL DEFAULT '{}'::jsonb;
