import json, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT=Path(__file__).with_name("ingest_shamela.py")
INIT=Path(__file__).with_name("init_db.py")

class ShamelaIngestSmokeTest(unittest.TestCase):
    def test_preserves_original_page_and_footnotes(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/"books"; book=root/"09__العلل"/"1__كتاب_العلل"
            book.mkdir(parents=True)
            (book/"book_metadata.json").write_text(json.dumps({
                "book_id":91,"title_ar":"كتاب العلل التجريبي","main_author_name_ar":"مؤلف",
                "is_hidden":False,"betaka_text":"بيانات الطبعة","volume_count_observed":2
            },ensure_ascii=False),encoding="utf-8")
            page={"page_id":4,"book_id":91,"shamela_page_id":404,"part":1,
                  "page_num":12,"sequence_num":3,"body":"النص الأصلي كما هو <span data-type='title'>باب</span>",
                  "footnotes":"¬١ حاشية","hints":None,"services_raw":None}
            (book/"pages.jsonl").write_text(json.dumps(page,ensure_ascii=False)+"\n",encoding="utf-8")
            dbpath=Path(td)/"research.sqlite"
            init=subprocess.run([sys.executable,str(INIT),"--db",str(dbpath)],capture_output=True,text=True)
            self.assertEqual(init.returncode,0,init.stdout+init.stderr)
            init_again=subprocess.run([sys.executable,str(INIT),"--db",str(dbpath)],capture_output=True,text=True)
            self.assertEqual(init_again.returncode,0,init_again.stdout+init_again.stderr)
            run=subprocess.run([sys.executable,str(SCRIPT),"--root",str(root),"--db",str(dbpath)],
                               capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            rerun=subprocess.run([sys.executable,str(SCRIPT),"--root",str(root),"--db",str(dbpath)],
                                  capture_output=True,text=True)
            self.assertEqual(rerun.returncode,0,rerun.stdout+rerun.stderr)
            db=sqlite3.connect(dbpath)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM source_witnesses").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM source_passages").fetchone()[0],1)
            row=db.execute("""SELECT p.text_original,a.footnotes_original,a.page_order,w.work_title
              FROM source_passages p JOIN passage_aux a USING(passage_id)
              JOIN source_witnesses w USING(witness_id)""").fetchone()
            self.assertEqual(row[0],page["body"])
            self.assertEqual(row[1],"¬١ حاشية")
            self.assertEqual(row[2],3)
            self.assertEqual(row[3],"كتاب العلل التجريبي")
            db.close()

if __name__=="__main__": unittest.main()
