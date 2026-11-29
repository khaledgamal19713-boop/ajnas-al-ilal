CREATE TABLE IF NOT EXISTS passage_aux (
  passage_id INTEGER PRIMARY KEY REFERENCES source_passages(passage_id),
  page_order INTEGER,
  shamela_page_id TEXT,
  footnotes_original TEXT,
  hints_json TEXT,
  services_raw_json TEXT,
  source_relative_path TEXT
);
CREATE INDEX IF NOT EXISTS idx_passage_aux_shamela_page ON passage_aux(shamela_page_id);
