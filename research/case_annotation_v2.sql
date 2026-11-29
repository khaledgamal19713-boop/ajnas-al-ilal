-- Additive v2 layer: explicit claims, evidence relations, and expert adjudication.
-- Existing source text, routes, statements and hypotheses remain unchanged.

CREATE TABLE IF NOT EXISTS case_claims (
  claim_id INTEGER PRIMARY KEY,
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  claim_kind TEXT NOT NULL CHECK(claim_kind IN (
    'route_difference','narrator_identity','connection','attribution',
    'chronology','textual_variant','critic_method','cause_of_illah','other'
  )),
  claim_text TEXT NOT NULL,
  claim_status TEXT NOT NULL DEFAULT 'proposed'
    CHECK(claim_status IN ('proposed','supported','weakened','rejected','unresolved')),
  asserted_by TEXT NOT NULL DEFAULT 'researcher',
  source_passage_id INTEGER REFERENCES source_passages(passage_id),
  start_offset INTEGER,
  end_offset INTEGER,
  created_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK(start_offset IS NULL OR start_offset >= 0),
  CHECK(end_offset IS NULL OR (start_offset IS NOT NULL AND end_offset >= start_offset))
);

CREATE TABLE IF NOT EXISTS claim_evidence (
  claim_id INTEGER NOT NULL REFERENCES case_claims(claim_id),
  evidence_id INTEGER NOT NULL REFERENCES evidence_items(evidence_id),
  relation TEXT NOT NULL CHECK(relation IN ('supports','opposes','contextual')),
  rationale TEXT,
  PRIMARY KEY(claim_id,evidence_id)
);

CREATE TABLE IF NOT EXISTS case_adjudications (
  adjudication_id INTEGER PRIMARY KEY,
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  adjudication_round INTEGER NOT NULL DEFAULT 1,
  verdict TEXT NOT NULL CHECK(verdict IN (
    'illah_established','illah_not_established','probable_illah',
    'disputed','insufficient_evidence','deferred'
  )),
  rationale TEXT NOT NULL,
  evidence_summary TEXT NOT NULL,
  alternative_explanations TEXT,
  reviewer TEXT NOT NULL,
  reviewer_qualification TEXT NOT NULL,
  source_refs_json TEXT NOT NULL CHECK(length(trim(source_refs_json)) > 2),
  adjudicated_at_utc TEXT NOT NULL,
  supersedes_adjudication_id INTEGER REFERENCES case_adjudications(adjudication_id),
  is_final INTEGER NOT NULL DEFAULT 0 CHECK(is_final IN (0,1)),
  UNIQUE(case_id,adjudication_round,reviewer)
);

CREATE TABLE IF NOT EXISTS adjudication_claims (
  adjudication_id INTEGER NOT NULL REFERENCES case_adjudications(adjudication_id),
  claim_id INTEGER NOT NULL REFERENCES case_claims(claim_id),
  disposition TEXT NOT NULL CHECK(disposition IN ('accepted','partly_accepted','rejected','unresolved')),
  rationale TEXT,
  PRIMARY KEY(adjudication_id,claim_id)
);

CREATE TABLE IF NOT EXISTS case_review_assignments (
  case_id INTEGER NOT NULL REFERENCES illal_cases(case_id),
  reviewer TEXT NOT NULL,
  reviewer_qualification TEXT NOT NULL,
  assignment_status TEXT NOT NULL DEFAULT 'assigned'
    CHECK(assignment_status IN ('assigned','in_review','submitted','recused')),
  assigned_at_utc TEXT NOT NULL,
  PRIMARY KEY(case_id,reviewer)
);

CREATE INDEX IF NOT EXISTS idx_claims_case_status ON case_claims(case_id,claim_status);
CREATE INDEX IF NOT EXISTS idx_adjudications_case_round ON case_adjudications(case_id,adjudication_round);
CREATE INDEX IF NOT EXISTS idx_adjudications_verdict ON case_adjudications(verdict);
