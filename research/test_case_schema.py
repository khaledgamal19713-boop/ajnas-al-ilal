import sqlite3, tempfile, unittest
from pathlib import Path
from research.init_db import initialize

class CaseSchemaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.sqlite"
        initialize(str(self.db_path))
        self.db = sqlite3.connect(self.db_path)
        self.db.execute("PRAGMA foreign_keys=ON")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_claims_require_known_case_and_controlled_status(self):
        self.db.execute("INSERT INTO illal_cases(case_id) VALUES (1)")
        self.db.execute("INSERT INTO case_claims(case_id,claim_kind,claim_text) VALUES (1,'route_difference','وجود اختلاف في الطريق')")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO case_claims(case_id,claim_kind,claim_text,claim_status) VALUES (1,'other','x','approved')")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO case_claims(case_id,claim_kind,claim_text) VALUES (999,'other','x')")

    def test_adjudication_is_explicit_and_provenance_required(self):
        self.db.execute("INSERT INTO illal_cases(case_id) VALUES (1)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("""INSERT INTO case_adjudications
              (case_id,verdict,rationale,evidence_summary,reviewer,reviewer_qualification,source_refs_json,adjudicated_at_utc)
              VALUES (1,'illah_established','سبب','دليل','مراجع','متخصص','[]','2026-11-29')""")
        self.db.execute("""INSERT INTO case_adjudications
          (case_id,verdict,rationale,evidence_summary,reviewer,reviewer_qualification,source_refs_json,adjudicated_at_utc)
          VALUES (1,'disputed','تعارض الأدلة','تحتاج مقابلة','مراجع','ناقد حديث','["علل/طبعة/1/10"]','2026-11-29')""")
        self.assertEqual(self.db.execute("SELECT verdict FROM case_adjudications").fetchone()[0], "disputed")

if __name__ == "__main__": unittest.main()
