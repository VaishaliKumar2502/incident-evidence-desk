-- One physical CSV/JSONL file may contain several independently cited records.
ALTER TABLE source_spans ADD COLUMN citation_source_id TEXT;
ALTER TABLE source_spans ADD COLUMN citation_version_id TEXT;
ALTER TABLE source_spans ADD COLUMN citation_span_id TEXT;
CREATE UNIQUE INDEX idx_source_spans_logical_citation
    ON source_spans(citation_source_id, citation_version_id, citation_span_id);
