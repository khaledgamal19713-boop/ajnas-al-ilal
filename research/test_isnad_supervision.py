import json, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT=Path(__file__).with_name("build_isnad_supervision.py")

class IsnadSupervisionTest(unittest.TestCase):
    def test_only_exact_single_chain_alignment_is_emitted(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); src=root/"hkg.db"; out=root/"weak.jsonl"
            db=sqlite3.connect(src)
            db.executescript("""
              CREATE TABLE books(id INTEGER PRIMARY KEY,name TEXT);
              CREATE TABLE hadiths(id INTEGER PRIMARY KEY,book_id INTEGER,no_inbook INTEGER,
                page_no INTEGER,group_id INTEGER,nass TEXT);
              CREATE TABLE sanads(id INTEGER PRIMARY KEY,hadith_id INTEGER);
              CREATE TABLE sanad_rawis(sanad_id INTEGER,pos INTEGER,rawi_id INTEGER);
              CREATE TABLE hadith_rawis(hadith_id INTEGER,seq INTEGER,rawi_id INTEGER,start INTEGER,end INTEGER);
              INSERT INTO books VALUES(1,'كتاب');
              INSERT INTO hadiths VALUES(10,1,1,2,77,'حدثنا زيد عن عمرو');
              INSERT INTO hadiths VALUES(11,1,2,3,78,'حدثنا بكر عن خالد');
              INSERT INTO sanads VALUES(100,10);
              INSERT INTO sanads VALUES(101,11);
              INSERT INTO sanad_rawis VALUES(100,0,999);
              INSERT INTO sanad_rawis VALUES(100,1,1);
              INSERT INTO sanad_rawis VALUES(100,2,2);
              INSERT INTO sanad_rawis VALUES(101,0,999);
              INSERT INTO sanad_rawis VALUES(101,1,3);
              INSERT INTO sanad_rawis VALUES(101,2,4);
              INSERT INTO hadith_rawis VALUES(10,0,1,7,10);
              INSERT INTO hadith_rawis VALUES(10,1,2,14,17);
              INSERT INTO hadith_rawis VALUES(11,0,3,7,10);
              INSERT INTO hadith_rawis VALUES(11,1,999,14,18);
            """)
            db.commit(); db.close()
            run=subprocess.run([sys.executable,str(SCRIPT),"--source",str(src),"--out",str(out)],
                               capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            rows=[json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["source_metadata"]["hadith_id"],10)
            self.assertEqual(rows[0]["target"]["chain_narrator_ids_author_to_sahabi"],[1,2])
            self.assertEqual(rows[0]["adjudication_status"],"source_structured_annotation")
if __name__=="__main__": unittest.main()
