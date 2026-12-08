-- Content-seat identity is the exact passage body digest; the checklist traces
-- every path/revision sharing a body through this column.
CREATE INDEX IF NOT EXISTS guide_sections_content_sha ON guide_sections(passage_sha256);
