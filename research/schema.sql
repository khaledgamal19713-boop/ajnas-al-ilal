PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS source_registry (
  source_id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  source_type TEXT NOT NULL,
  canonical_url TEXT NOT NULL,
  license_label TEXT,
  snapshot_revision TEXT,
  retrieved_at_utc TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS source_witnesses (
  witness_id INTEGER PRIMARY KEY,
  source_id TEXT NOT NULL REFERENCES source_registry(source_id),
  external_book_id TEXT,
  work_title TEXT NOT NULL,
  author TEXT,
  editor TEXT,
  publisher TEXT,
  edition_statement TEXT,
  volume_count INTEGER,
  publication_year TEXT,
  digital_url TEXT,
  witness_type TEXT NOT NULL CHECK(witness_type IN
    ('printed_edition','manuscript','digital_scan','digital_text','database_record')),
  verification_status TEXT NOT NULL DEFAULT 'unverified'
    CHECK(verification_status IN ('unverified','partially_verified','collated','verified')),
  notes TEXT
);

CREATE TABLE IF NOT EXISTS source_passages (
  passage_id INTEGER PRIMARY KEY,
  witness_id INTEGER NOT NULL REFERENCES source_witnesses(witness_id),
  external_book_id TEXT,
  external_page_id TEXT,
  volume_label TEXT,
  page_label TEXT,
  section_heading TEXT,
  text_original TEXT NOT NULL,
  text_normalized TEXT,
  text_sha256 TEXT,
  start_offset INTEGER,
  end_offset INTEGER,
  extraction_method TEXT NOT NULL DEFAULT 'manual',
  review_status TEXT NOT NULL DEFAULT 'unreviewed'
    CHECK(review_status IN ('unreviewed','machine_extracted','human_reviewed','collated')),
  UNIQUE(witness_id, external_book_id, external_page_id, start_offset, end_offset)
);

CREATE TABLE IF NOT EXISTS illal_cases (
  case_id INTEGER PRIMARY KEY,
  canonical_title TEXT,
  hadith_subject TEXT,
  question_number TEXT,
  source_passage_id INTEGER REFERENCES source_passages(passage_id),
  case_status TEXT NOT NULL DEFAULT 'candidate'
    CHECK(case_status IN ('candidate','transcribed','structured','reviewed','collated','adjudicated')),
  identity_resolution_status TEXT NOT NULL DEFAULT 'unresolved'
    CHECK(identity_resolution_status IN ('unresolved','partial','resolved')),
  notes TEXT
);

CREATE TABLE IF NOT EXISTS case_passages (
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  passage_id INTEGER NOT NULL REFERENCES source_passages(passage_id),
  passage_role TEXT NOT NULL CHECK(passage_role IN
    ('question','narration','critic_response','commentary','cross_reference','edition_variant')),
  PRIMARY KEY(case_id, passage_id, passage_role)
);

CREATE TABLE IF NOT EXISTS narrators (
  narrator_id INTEGER PRIMARY KEY,
  canonical_name TEXT NOT NULL,
  kunya TEXT,
  nisba TEXT,
  death_year_hijri TEXT,
  identity_status TEXT NOT NULL DEFAULT 'unresolved'
    CHECK(identity_status IN ('unresolved','proposed','verified','rejected')),
  identity_basis TEXT
);

CREATE TABLE IF NOT EXISTS narrator_name_forms (
  form_id INTEGER PRIMARY KEY,
  narrator_id INTEGER NOT NULL REFERENCES narrators(narrator_id),
  name_form TEXT NOT NULL,
  form_type TEXT,
  source_passage_id INTEGER REFERENCES source_passages(passage_id),
  is_exact_quote INTEGER NOT NULL DEFAULT 1 CHECK(is_exact_quote IN (0,1))
);

CREATE TABLE IF NOT EXISTS case_routes (
  route_id INTEGER PRIMARY KEY,
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  source_passage_id INTEGER NOT NULL REFERENCES source_passages(passage_id),
  route_label TEXT,
  source_work TEXT,
  source_locator TEXT,
  attribution_status TEXT CHECK(attribution_status IN
    ('marfu','mawquf','maqtu','mursal','other','unclear')),
  chain_text_original TEXT NOT NULL,
  chain_parse_status TEXT NOT NULL DEFAULT 'unparsed'
    CHECK(chain_parse_status IN ('unparsed','machine_parsed','human_corrected','verified')),
  notes TEXT
);

CREATE TABLE IF NOT EXISTS route_segments (
  segment_id INTEGER PRIMARY KEY,
  route_id INTEGER NOT NULL REFERENCES case_routes(route_id),
  position INTEGER NOT NULL,
  narrator_id INTEGER REFERENCES narrators(narrator_id),
  narrator_mention_original TEXT NOT NULL,
  transmission_formula TEXT,
  start_offset INTEGER,
  end_offset INTEGER,
  identity_resolution TEXT NOT NULL DEFAULT 'unresolved'
    CHECK(identity_resolution IN ('unresolved','candidate','verified','ambiguous')),
  UNIQUE(route_id, position)
);

CREATE TABLE IF NOT EXISTS critic_statements (
  statement_id INTEGER PRIMARY KEY,
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  critic_name_original TEXT NOT NULL,
  critic_id INTEGER,
  statement_text_original TEXT NOT NULL,
  statement_type TEXT,
  certainty TEXT NOT NULL DEFAULT 'not_coded'
    CHECK(certainty IN ('explicit','probable','possible','question','not_coded')),
  source_passage_id INTEGER NOT NULL REFERENCES source_passages(passage_id),
  start_offset INTEGER,
  end_offset INTEGER,
  transcription_status TEXT NOT NULL DEFAULT 'unreviewed'
    CHECK(transcription_status IN ('unreviewed','checked','collated'))
);

CREATE TABLE IF NOT EXISTS evidence_items (
  evidence_id INTEGER PRIMARY KEY,
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  evidence_type TEXT NOT NULL,
  evidence_text_original TEXT,
  evidence_summary TEXT,
  source_passage_id INTEGER REFERENCES source_passages(passage_id),
  related_route_id INTEGER REFERENCES case_routes(route_id),
  related_narrator_id INTEGER REFERENCES narrators(narrator_id),
  polarity TEXT NOT NULL DEFAULT 'unclassified'
    CHECK(polarity IN ('supports','opposes','contextual','unclassified')),
  coding_status TEXT NOT NULL DEFAULT 'uncoded'
    CHECK(coding_status IN ('uncoded','machine_suggested','human_verified'))
);

CREATE TABLE IF NOT EXISTS critical_hypotheses (
  hypothesis_id INTEGER PRIMARY KEY,
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  hypothesis_text TEXT NOT NULL,
  proposed_origin_narrator_id INTEGER REFERENCES narrators(narrator_id),
  hypothesis_status TEXT NOT NULL DEFAULT 'open'
    CHECK(hypothesis_status IN ('open','supported','weakened','rejected','unresolved')),
  proposed_by TEXT NOT NULL DEFAULT 'researcher',
  review_notes TEXT
);

CREATE TABLE IF NOT EXISTS hypothesis_evidence (
  hypothesis_id INTEGER NOT NULL REFERENCES critical_hypotheses(hypothesis_id),
  evidence_id INTEGER NOT NULL REFERENCES evidence_items(evidence_id),
  relation TEXT NOT NULL CHECK(relation IN ('supports','opposes','contextual')),
  PRIMARY KEY(hypothesis_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS annotation_reviews (
  review_id INTEGER PRIMARY KEY,
  object_type TEXT NOT NULL,
  object_id INTEGER NOT NULL,
  reviewer TEXT NOT NULL,
  decision TEXT NOT NULL CHECK(decision IN ('accept','correct','reject','defer')),
  correction_json TEXT,
  rationale TEXT,
  reviewed_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_splits (
  object_type TEXT NOT NULL,
  object_id INTEGER NOT NULL,
  split_name TEXT NOT NULL CHECK(split_name IN ('train','validation','test','holdout')),
  split_policy TEXT NOT NULL,
  PRIMARY KEY(object_type, object_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
  audit_id INTEGER PRIMARY KEY,
  object_type TEXT NOT NULL,
  object_id INTEGER NOT NULL,
  action TEXT NOT NULL,
  actor TEXT NOT NULL,
  timestamp_utc TEXT NOT NULL,
  before_json TEXT,
  after_json TEXT,
  rationale TEXT
);

CREATE INDEX IF NOT EXISTS idx_passages_witness ON source_passages(witness_id);
CREATE INDEX IF NOT EXISTS idx_cases_status ON illal_cases(case_status);
CREATE INDEX IF NOT EXISTS idx_routes_case ON case_routes(case_id);
CREATE INDEX IF NOT EXISTS idx_segments_narrator ON route_segments(narrator_id);
CREATE INDEX IF NOT EXISTS idx_statements_case ON critic_statements(case_id);
CREATE INDEX IF NOT EXISTS idx_evidence_case_type ON evidence_items(case_id,evidence_type);
CREATE INDEX IF NOT EXISTS idx_hypotheses_case ON critical_hypotheses(case_id);

CREATE UNIQUE INDEX IF NOT EXISTS uq_witness_source_book ON source_witnesses(source_id,external_book_id);
