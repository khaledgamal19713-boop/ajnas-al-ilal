#!/usr/bin/env python3
"""Validate provenance and split hygiene for human-reviewed training JSONL."""
import argparse, json
from pathlib import Path

ALLOWED={"human_verified","expert_adjudicated"}
SPLITS={"train","validation","test","holdout"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True)
    a=p.parse_args()
    seen_ids=set(); case_splits={}; counts={s:0 for s in SPLITS}; errors=[]
    for line_no,line in enumerate(Path(a.input).read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        try: x=json.loads(line)
        except Exception as e:
            errors.append(f"line {line_no}: invalid JSON: {e}"); continue
        required=("example_id","case_id","split","adjudication_status","source_refs","messages")
        missing=[k for k in required if k not in x]
        if missing: errors.append(f"line {line_no}: missing {missing}"); continue
        if x["example_id"] in seen_ids: errors.append(f"line {line_no}: duplicate example_id {x['example_id']}")
        seen_ids.add(x["example_id"])
        if x["split"] not in SPLITS: errors.append(f"line {line_no}: invalid split {x['split']}")
        else: counts[x["split"]]+=1
        if x["adjudication_status"] not in ALLOWED:
            errors.append(f"line {line_no}: data is not human-verified")
        if not isinstance(x["source_refs"],list) or not x["source_refs"]:
            errors.append(f"line {line_no}: source_refs must be a non-empty list")
        if not isinstance(x["messages"],list) or len(x["messages"])<2:
            errors.append(f"line {line_no}: messages must contain a prompt and response")
        elif x["messages"][-1].get("role")!="assistant":
            errors.append(f"line {line_no}: final message must be assistant")
        old=case_splits.setdefault(x["case_id"],x["split"])
        if old!=x["split"]:
            errors.append(f"line {line_no}: case leakage across {old}/{x['split']}: {x['case_id']}")
        if x.get("synthetic") is True:
            errors.append(f"line {line_no}: synthetic example is forbidden")
    if counts["train"]==0: errors.append("training split is empty")
    if counts["test"]==0: errors.append("test split is empty; keep a case-disjoint holdout")
    report={"examples":len(seen_ids),"split_counts":counts,"unique_cases":len(case_splits),"errors":errors}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(1 if errors else 0)
if __name__=="__main__": main()
