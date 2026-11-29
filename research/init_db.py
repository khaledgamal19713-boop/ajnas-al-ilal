#!/usr/bin/env python3
"""Initialize and verify the research annotation database."""
import argparse, sqlite3
from pathlib import Path

def initialize(db_path, schema_path=None):
    here = Path(__file__).resolve().parent
    schema = Path(schema_path or here / "schema.sql").read_text(encoding="utf-8")
    db = sqlite3.connect(db_path)
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(schema)
    cols = {r[1] for r in db.execute("PRAGMA table_info(source_witnesses)")}
    if "external_book_id" not in cols:
        db.execute("ALTER TABLE source_witnesses ADD COLUMN external_book_id TEXT")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_witness_source_book ON source_witnesses(source_id,external_book_id)")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_passage_witness_page ON source_passages(witness_id,external_book_id,external_page_id)")
    db.executescript((here / "passage_aux.sql").read_text(encoding="utf-8"))
    db.executescript((here / "case_annotation_v2.sql").read_text(encoding="utf-8"))
    db.executescript((here / "text_mining_v1.sql").read_text(encoding="utf-8"))
    db.commit()
    violations = db.execute("PRAGMA foreign_key_check").fetchall()
    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    db.close()
    if integrity != "ok" or violations:
        raise RuntimeError({"integrity": integrity, "foreign_key_violations": len(violations)})
    return {"integrity": integrity, "foreign_key_violations": len(violations)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--schema", default=None)
    a=p.parse_args()
    print(initialize(a.db, a.schema))

if __name__=="__main__": main()
