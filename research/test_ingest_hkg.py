import json, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT=Path(__file__).with_name("ingest_hkg.py")

class IngestSmokeTest(unittest.TestCase):
    def test_extracts_two_routes_and_preserves_source_ids(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); src=root/"source.db"; out=root/"out"
            db=sqlite3.connect(src)
            db.executescript("""
              CREATE TABLE books(id INTEGER PRIMARY KEY,name TEXT,author_name TEXT);
              CREATE TABLE hadiths(id INTEGER PRIMARY KEY,book_id INTEGER,no_inbook INTEGER,page_no INTEGER,
                type_no INTEGER,type TEXT,matn_no INTEGER,matn TEXT,nass TEXT,matn_start INTEGER,matn_end INTEGER,group_id INTEGER);
              CREATE TABLE sanads(id INTEGER PRIMARY KEY,hadith_id INTEGER,matn_no INTEGER,matn TEXT,hukum TEXT,
                group_id INTEGER,takhrij INTEGER,max_rank INTEGER,length INTEGER);
              CREATE TABLE sanad_rawis(sanad_id INTEGER,pos INTEGER,rawi_id INTEGER);
              CREATE TABLE rawis(id INTEGER PRIMARY KEY,name TEXT,nickname TEXT,rank_no INTEGER,rank TEXT,
                tabaka INTEGER,has_tadlis INTEGER,has_ikhtilat INTEGER,is_stub INTEGER);
              CREATE TABLE alems(id INTEGER PRIMARY KEY);
              CREATE TABLE aqwal(id INTEGER PRIMARY KEY);
              CREATE TABLE meaning_groups(id INTEGER PRIMARY KEY,nass TEXT,matn_no INTEGER,is_qudsi INTEGER,
                sahaba_qty INTEGER,repeat_qty INTEGER);
              INSERT INTO books VALUES(1,'كتاب اختبار','مؤلف اختبار');
              INSERT INTO meaning_groups VALUES(7,'طرف المتن',0,0,1,2);
              INSERT INTO hadiths VALUES(11,1,1,10,1,'مرفوع',0,'صحيح','نص الحديث الأول',4,14,7);
              INSERT INTO hadiths VALUES(12,1,2,11,1,'مرفوع',0,'صحيح','نص الحديث الثاني',4,14,7);
              INSERT INTO sanads VALUES(101,11,0,'صحيح','',7,1,1,2);
              INSERT INTO sanads VALUES(102,12,0,'صحيح','',7,1,1,2);
              INSERT INTO rawis VALUES(1,'راو أول','','1','ثقة',2,0,0,0);
              INSERT INTO rawis VALUES(2,'راو ثان','','1','ثقة',3,0,0,0);
              INSERT INTO sanad_rawis VALUES(101,0,1);
              INSERT INTO sanad_rawis VALUES(101,1,2);
              INSERT INTO sanad_rawis VALUES(102,0,1);
              INSERT INTO sanad_rawis VALUES(102,1,2);
            """)
            db.commit(); db.close()
            run=subprocess.run([sys.executable,str(SCRIPT),"--source",str(src),"--out",str(out)],
                capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stderr+run.stdout)
            groups=[json.loads(x) for x in (out/"candidate_groups.jsonl").read_text(encoding="utf-8").splitlines()]
            routes=[json.loads(x) for x in (out/"candidate_routes.jsonl").read_text(encoding="utf-8").splitlines()]
            report=json.loads((out/"ingest_report.json").read_text(encoding="utf-8"))
            self.assertEqual(len(groups),1)
            self.assertEqual(groups[0]["group_id"],7)
            self.assertEqual(len(routes),2)
            self.assertEqual({r["sanad_id"] for r in routes},{101,102})
            self.assertEqual(routes[0]["chain_signature_ids"],[1,2])
            self.assertTrue(report["source_opened_read_only"])

if __name__=="__main__": unittest.main()
