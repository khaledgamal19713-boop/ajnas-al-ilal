#!/usr/bin/env python3
"""Initialize the research annotation database from schema.sql."""
import argparse, sqlite3
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--schema", default=str(Path(__file__).with_name("schema.sql")))
    a=p.parse_args()
    schema=Path(a.schema).read_text(encoding="utf-8")
    db=sqlite3.connect(a.db)
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(schema)
    aux=Path(__file__).with_name("passage_aux.sql").read_text(encoding="utf-8")
    db.executescript(aux)
    db.commit()
    violations=db.execute("PRAGMA foreign_key_check").fetchall()
    integrity=db.execute("PRAGMA integrity_check").fetchone()[0]
    db.close()
    print({"integrity":integrity,"foreign_key_violations":len(violations)})
    if integrity!="ok" or violations:
        raise SystemExit(1)
if __name__=="__main__": main()
