import json, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT=Path(__file__).with_name("build_critic_act_dataset.py")

class CriticDatasetBuilderTests(unittest.TestCase):
    def test_exports_valid_jsonl_and_book_level_splits(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); source=root/"source.jsonl"; output=root/"out.jsonl"
            rows=[]
            # Deterministically spread enough books across all three splits.
            for i in range(160):
                rows.append({"candidate_id":i,"marker_family":"question_to_father" if i%2==0 else "explicit_criticism",
                    "candidate_text":f"نص عربي تجريبي للكتاب {i}","source_id":"shamela",
                    "external_book_id":str(i),"external_page_id":str(i),
                    "marker_text":"سألت أبي","marker_start":0,"marker_end":8,
                    "work_title":f"كتاب {i}","author":"مؤلف","canonical_url":"https://example.org"})
            source.write_text("\n".join(json.dumps(x,ensure_ascii=False) for x in rows),encoding="utf-8")
            run=subprocess.run([sys.executable,str(SCRIPT),"--input",str(source),"--output",str(output)],
                capture_output=True,text=True)
            self.assertEqual(run.returncode,0,msg=run.stderr+run.stdout)
            result=[json.loads(x) for x in output.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(result),160)
            self.assertEqual({x["label"] for x in result},{"question_to_father","explicit_criticism"})
            self.assertEqual({x["split"] for x in result},{"train","validation","test"})
            self.assertTrue(all(x["source_refs"][0]["book_id"]==str(i) for i,x in enumerate(result)))
            self.assertTrue(all(x["supervision_status"]=="weak_regex_marker_family" for x in result))
            # A given book must never appear in more than one split.
            by_book={}
            for x in result:
                book=x["source_refs"][0]["book_id"]
                by_book.setdefault(book,set()).add(x["split"])
            self.assertTrue(all(len(v)==1 for v in by_book.values()))

if __name__=="__main__":unittest.main()
