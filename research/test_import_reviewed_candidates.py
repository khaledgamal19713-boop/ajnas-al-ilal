import json, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import contextlib, io, sys
from research.init_db import initialize
from research.import_reviewed_candidates import main

class CandidateImportTests(unittest.TestCase):
    def test_only_accepted_reviewed_candidates_create_case_shells(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); dbp=root/"db.sqlite"; inp=root/"review.jsonl"
            initialize(str(dbp))
            db=sqlite3.connect(dbp)
            db.execute("INSERT INTO source_registry(source_id,title,source_type,canonical_url) VALUES('s','S','x','https://example.org')")
            db.execute("INSERT INTO source_witnesses(source_id,work_title,witness_type) VALUES('s','علل الاختبار','digital_text')")
            db.execute("INSERT INTO source_passages(witness_id,text_original,external_book_id,external_page_id) VALUES(1,'سألت أبي','1','10')")
            db.execute("""INSERT INTO text_mining_candidates
              (passage_id,marker_family,marker_text,marker_start,marker_end,window_start,window_end,candidate_text,extractor_version)
              VALUES(1,'question_to_father','سألت أبي',0,8,0,8,'سألت أبي','test')""")
            db.commit(); db.close()
            rows=[
              {"candidate_id":1,"review":{"review_status":"accepted_as_case","reviewer":"ناقد","passage_role":"question","note":"راجعته"}},
              {"candidate_id":2,"review":{"review_status":"rejected","reviewer":"ناقد"}}
            ]
            inp.write_text("\n".join(json.dumps(x,ensure_ascii=False) for x in rows),encoding="utf-8")
            args=["import_reviewed_candidates.py","--db",str(dbp),"--input",str(inp)]
            with patch.object(sys,"argv",args),contextlib.redirect_stdout(io.StringIO()): main()
            db=sqlite3.connect(dbp)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM illal_cases").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT passage_role FROM case_passages").fetchone()[0],"question")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM candidate_case_links").fetchone()[0],1)
            db.close()

if __name__=="__main__": unittest.main()
