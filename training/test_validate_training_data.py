import json, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT=Path(__file__).with_name("validate_training_data.py")

class TrainingDataValidationTest(unittest.TestCase):
    def run_validator(self, rows):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"data.jsonl"
            p.write_text("".join(json.dumps(x,ensure_ascii=False)+"\n" for x in rows),encoding="utf-8")
            return subprocess.run([sys.executable,str(SCRIPT),"--input",str(p)],capture_output=True,text=True)

    def row(self,example,case,split):
        return {"example_id":example,"case_id":case,"split":split,
                "adjudication_status":"human_verified","source_refs":["علل/طبعة/1/20"],
                "messages":[{"role":"user","content":"حلل"},{"role":"assistant","content":"جواب موثق"}]}

    def test_accepts_verified_disjoint_cases(self):
        r=self.run_validator([self.row("e1","c1","train"),self.row("e2","c2","test")])
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)

    def test_rejects_case_leakage(self):
        r=self.run_validator([self.row("e1","c1","train"),self.row("e2","c1","test")])
        self.assertNotEqual(r.returncode,0)
        self.assertIn("case leakage",r.stdout)

    def test_rejects_unverified_example(self):
        x=self.row("e1","c1","train"); x["adjudication_status"]="machine_generated"
        r=self.run_validator([x])
        self.assertNotEqual(r.returncode,0)
        self.assertIn("not human-verified",r.stdout)

if __name__=="__main__": unittest.main()
