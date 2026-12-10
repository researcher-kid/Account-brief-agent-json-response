-- Training guide table read by the agent (GUIDE_TABLE). One row per guide section.
-- Load the Nuclear PPA Sales Coach Training Guide into it (one row per section).
-- id must end in "-<number>" (e.g. "guide-1", "guide-2") because the agent orders sections by it.
CREATE TABLE IF NOT EXISTS retail_ingest_stage.bronze_salesforce.coach_corpus (
  id         STRING NOT NULL,
  title      STRING,   -- document title (same on every row)
  section    STRING,   -- section heading
  version    STRING,   -- guide version (same on every row)
  status     STRING,
  updated_at STRING,   -- ISO date or timestamp text, e.g. 2026-07-06
  content    STRING    -- section text
);
