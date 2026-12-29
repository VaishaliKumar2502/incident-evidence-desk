-- Additive: preserve structured claim/citation relationships for reopened conversations.
ALTER TABLE demo_messages
    ADD COLUMN IF NOT EXISTS claims_json JSONB NOT NULL DEFAULT '[]'::jsonb;
