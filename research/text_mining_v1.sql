-- Candidate discovery only: markers are not verified case boundaries or verdicts.
CREATE TABLE IF NOT EXISTS text_mining_candidates (
  candidate_id INTEGER PRIMARY KEY,
  passage_id INTEGER NOT NULL REFERENCES source_passages(passage_id),
  marker_family TEXT NOT NULL,
  marker_text TEXT NOT NULL,
  marker_start INTEGER NOT NULL CHECK(marker_start >= 0),
  marker_end INTEGER NOT NULL CHECK(marker_end > marker_start),
  window_start INTEGER NOT NULL CHECK(window_start >= 0),
  window_end INTEGER NOT NULL CHECK(window_end > window_start),
  candidate_text TEXT NOT NULL,
  extractor_version TEXT NOT NULL,
  review_status TEXT NOT NULL DEFAULT 'pending'
    CHECK(review_status IN ('pending','accepted_as_case','rejected','merged')),
  reviewer TEXT,
  review_note TEXT,
  created_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(passage_id,marker_family,marker_start,marker_end)
);
CREATE INDEX IF NOT EXISTS idx_text_candidates_review
  ON text_mining_candidates(review_status,marker_family);
CREATE INDEX IF NOT EXISTS idx_text_candidates_passage
  ON text_mining_candidates(passage_id);

CREATE TABLE IF NOT EXISTS candidate_case_links (
  candidate_id INTEGER PRIMARY KEY REFERENCES text_mining_candidates(candidate_id),
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  imported_by TEXT NOT NULL,
  imported_at_utc TEXT NOT NULL,
  UNIQUE(case_id,candidate_id)
);
CREATE INDEX IF NOT EXISTS idx_candidate_case_links_case
  ON candidate_case_links(case_id);
