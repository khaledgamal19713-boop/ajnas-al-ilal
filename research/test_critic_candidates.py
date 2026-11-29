import sqlite3, tempfile, unittest, json, sys, contextlib, io
from unittest.mock import patch
from pathlib import Path
from research.init_db import initialize
from research.extract_critic_candidates import find_candidates, main

class CriticCandidateTests(unittest.TestCase):
    def test_markers_preserve_exact_offsets_and_do_not_make_verdicts(self):
        text="قال الراوي: سألت أبي عن هذا الحديث فقال: لا يصح."
        hits=find_candidates(text,400)
        question=next(x for x in hits if x["family"]=="question_to_father")
        self.assertEqual(text[question["start"]:question["end"]], "سألت أبي")
        self.assertEqual(text[question["window_start"]:question["window_end"]], text)
        self.assertNotIn("verdict", question)

    def test_database_candidate_is_pending_and_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            dbp=Path(td)/"r.sqlite"
            initialize(str(dbp))
            db=sqlite3.connect(dbp)
            db.execute("INSERT INTO source_registry(source_id,title,source_type,canonical_url) VALUES('s','S','x','https://example.org')")
            db.execute("""INSERT INTO source_witnesses(source_id,work_title,witness_type)
                          VALUES('s','علل الاختبار','digital_text')""")
            db.execute("""INSERT INTO source_passages(witness_id,text_original,external_book_id,external_page_id)
                          VALUES(1,'سألت أبي عن الحديث','1','1')""")
            hit=find_candidates("سألت أبي عن الحديث",400)[0]
            for _ in range(2):
                db.execute("""INSERT OR IGNORE INTO text_mining_candidates
                  (passage_id,marker_family,marker_text,marker_start,marker_end,window_start,window_end,candidate_text,extractor_version)
                  VALUES(1,?,?,?,?,?,?,?,'test')""",
                  (hit["family"],hit["marker"],hit["start"],hit["end"],hit["window_start"],hit["window_end"],"سألت أبي عن الحديث"))
            db.commit()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM text_mining_candidates").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT review_status FROM text_mining_candidates").fetchone()[0],"pending")
            db.close()

    def test_full_scan_exports_parseable_jsonl_with_source_locator(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); dbp=root/"r.sqlite"; out=root/"candidates.jsonl"
            initialize(str(dbp))
            db=sqlite3.connect(dbp)
            db.execute("INSERT INTO source_registry(source_id,title,source_type,canonical_url) VALUES('s','S','x','https://example.org')")
            db.execute("INSERT INTO source_witnesses(source_id,work_title,witness_type) VALUES('s','علل الاختبار','digital_text')")
            db.execute("INSERT INTO source_passages(witness_id,text_original,external_book_id,external_page_id,volume_label,page_label) VALUES(1,'سألت أبي عن الحديث','1','8','1','8')")
            db.commit(); db.close()
            args=["extract_critic_candidates.py","--db",str(dbp),"--jsonl",str(out)]
            with patch.object(sys,"argv",args), contextlib.redirect_stdout(io.StringIO()):
                main()
            rows=[json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["work_title"],"علل الاختبار")
            self.assertEqual(rows[0]["external_page_id"],"8")
            self.assertEqual(rows[0]["review_status"],"pending")

if __name__=="__main__": unittest.main()
