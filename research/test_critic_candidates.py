import sqlite3, tempfile, unittest
from pathlib import Path
from research.init_db import initialize
from research.extract_critic_candidates import find_candidates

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

if __name__=="__main__": unittest.main()
