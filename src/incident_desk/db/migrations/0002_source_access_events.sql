-- Source metadata is immutable. Access changes are append-only and take effect
-- immediately for every revision; old citations must be checked again on read.
CREATE TABLE source_access_events (
    id BIGSERIAL PRIMARY KEY,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id),
    access_rule TEXT NOT NULL,
    changed_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_source_access_latest ON source_access_events(source_version_id, id DESC);
