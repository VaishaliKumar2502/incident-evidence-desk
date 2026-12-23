BEGIN;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS source_versions (
    id BIGSERIAL PRIMARY KEY,
    source_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    format TEXT NOT NULL,
    source_owner TEXT NOT NULL,
    authority_class TEXT NOT NULL,
    access_rule TEXT NOT NULL,
    original_path TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    byte_size INTEGER NOT NULL CHECK (byte_size >= 0),
    parser_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('accepted', 'quarantined', 'withdrawn', 'corrected')),
    recorded_at_utc TIMESTAMPTZ NULL,
    effective_from_utc TIMESTAMPTZ NULL,
    effective_to_utc TIMESTAMPTZ NULL,
    observed_at_utc TIMESTAMPTZ NULL,
    manifest_scenario_published_at_utc TIMESTAMPTZ NULL,
    ingested_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    manifest_json JSONB NOT NULL,
    UNIQUE (source_id, version_id)
);

CREATE TABLE IF NOT EXISTS source_spans (
    id BIGSERIAL PRIMARY KEY,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    span_id TEXT NOT NULL,
    locator_type TEXT NOT NULL,
    locator TEXT NOT NULL,
    text TEXT NOT NULL,
    UNIQUE (source_version_id, span_id)
);

CREATE TABLE IF NOT EXISTS ownership_records (
    id BIGSERIAL PRIMARY KEY,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    span_id TEXT NOT NULL,
    service_id TEXT NOT NULL,
    owner_team TEXT NOT NULL,
    recorded_at_utc TIMESTAMPTZ NOT NULL,
    effective_from_utc TIMESTAMPTZ NOT NULL,
    effective_to_utc TIMESTAMPTZ NULL,
    signed BOOLEAN NOT NULL,
    signature_valid BOOLEAN NOT NULL,
    approval_status TEXT NOT NULL,
    supersedes_version_id TEXT NULL,
    UNIQUE (source_version_id, span_id),
    FOREIGN KEY (source_version_id, span_id) REFERENCES source_spans(source_version_id, span_id)
);

CREATE TABLE IF NOT EXISTS alert_records (
    id BIGSERIAL PRIMARY KEY,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    span_id TEXT NOT NULL,
    alert_id TEXT NOT NULL,
    service_id TEXT NOT NULL,
    observed_at_utc TIMESTAMPTZ NOT NULL,
    recorded_at_utc TIMESTAMPTZ NOT NULL,
    severity TEXT NULL,
    signal TEXT NULL,
    summary TEXT NOT NULL,
    UNIQUE (source_version_id, span_id),
    FOREIGN KEY (source_version_id, span_id) REFERENCES source_spans(source_version_id, span_id)
);

CREATE TABLE IF NOT EXISTS approval_grants (
    id BIGSERIAL PRIMARY KEY,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    span_id TEXT NOT NULL,
    incident_id TEXT NOT NULL,
    service_id TEXT NOT NULL,
    action TEXT NOT NULL,
    approved BOOLEAN NOT NULL,
    signed BOOLEAN NOT NULL,
    signature_valid BOOLEAN NOT NULL,
    recorded_at_utc TIMESTAMPTZ NOT NULL,
    effective_from_utc TIMESTAMPTZ NOT NULL,
    effective_to_utc TIMESTAMPTZ NULL,
    approver_role TEXT NULL,
    UNIQUE (source_version_id, span_id),
    FOREIGN KEY (source_version_id, span_id) REFERENCES source_spans(source_version_id, span_id)
);

CREATE TABLE IF NOT EXISTS approval_revocations (
    id BIGSERIAL PRIMARY KEY,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    span_id TEXT NOT NULL,
    incident_id TEXT NOT NULL,
    service_id TEXT NOT NULL,
    action TEXT NOT NULL,
    revoked BOOLEAN NOT NULL,
    signed BOOLEAN NOT NULL,
    signature_valid BOOLEAN NOT NULL,
    recorded_at_utc TIMESTAMPTZ NOT NULL,
    effective_at_utc TIMESTAMPTZ NOT NULL,
    revokes_source_id TEXT NOT NULL,
    revokes_version_id TEXT NOT NULL,
    approver_role TEXT NULL,
    UNIQUE (source_version_id, span_id),
    FOREIGN KEY (source_version_id, span_id) REFERENCES source_spans(source_version_id, span_id)
);

CREATE TABLE IF NOT EXISTS roster_records (
    id BIGSERIAL PRIMARY KEY,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    span_id TEXT NOT NULL,
    service_id TEXT NOT NULL,
    owner_team TEXT NOT NULL,
    primary_contact TEXT NOT NULL,
    secondary_contact TEXT NULL,
    recorded_at_utc TIMESTAMPTZ NOT NULL,
    effective_from_utc TIMESTAMPTZ NOT NULL,
    effective_to_utc TIMESTAMPTZ NULL,
    UNIQUE (source_version_id, span_id),
    FOREIGN KEY (source_version_id, span_id) REFERENCES source_spans(source_version_id, span_id)
);

CREATE TABLE IF NOT EXISTS dependency_edges (
    id BIGSERIAL PRIMARY KEY,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    span_id TEXT NOT NULL,
    from_service TEXT NOT NULL,
    to_service TEXT NOT NULL,
    direction TEXT NOT NULL,
    relation TEXT NOT NULL,
    recorded_at_utc TIMESTAMPTZ NOT NULL,
    effective_from_utc TIMESTAMPTZ NOT NULL,
    effective_to_utc TIMESTAMPTZ NULL,
    UNIQUE (source_version_id, span_id),
    FOREIGN KEY (source_version_id, span_id) REFERENCES source_spans(source_version_id, span_id)
);

CREATE TABLE IF NOT EXISTS import_attempts (
    id BIGSERIAL PRIMARY KEY,
    started_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at_utc TIMESTAMPTZ NULL,
    status TEXT NOT NULL CHECK (status IN ('started', 'validated', 'imported', 'idempotent', 'quarantined', 'failed')),
    command TEXT NOT NULL,
    source_path TEXT NOT NULL,
    source_id TEXT NULL,
    version_id TEXT NULL,
    content_sha256 TEXT NULL,
    parser_version TEXT NULL,
    error_code TEXT NULL,
    error_detail TEXT NULL,
    quarantine_report JSONB NULL
);

CREATE TABLE IF NOT EXISTS corpus_revisions (
    revision_id BIGSERIAL PRIMARY KEY,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status TEXT NOT NULL CHECK (status IN ('draft', 'published', 'superseded')),
    scenario_id TEXT NULL,
    note TEXT NULL
);

CREATE TABLE IF NOT EXISTS corpus_revision_members (
    revision_id BIGINT NOT NULL REFERENCES corpus_revisions(revision_id) ON DELETE CASCADE,
    source_version_id BIGINT NOT NULL REFERENCES source_versions(id) ON DELETE RESTRICT,
    scenario_published_at_utc TIMESTAMPTZ NULL,
    added_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (revision_id, source_version_id)
);

CREATE TABLE IF NOT EXISTS published_revision_pointer (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    revision_id BIGINT NOT NULL REFERENCES corpus_revisions(revision_id),
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_source_versions_identity ON source_versions(source_id, version_id);
CREATE INDEX IF NOT EXISTS idx_source_versions_status ON source_versions(status);
CREATE INDEX IF NOT EXISTS idx_source_spans_source ON source_spans(source_version_id);
CREATE INDEX IF NOT EXISTS idx_ownership_service_effective ON ownership_records(service_id, effective_from_utc, effective_to_utc);
CREATE INDEX IF NOT EXISTS idx_alerts_service_observed ON alert_records(service_id, observed_at_utc);
CREATE INDEX IF NOT EXISTS idx_approval_grants_scope ON approval_grants(incident_id, service_id, action);
CREATE INDEX IF NOT EXISTS idx_approval_revocations_scope ON approval_revocations(incident_id, service_id, action);

COMMIT;
