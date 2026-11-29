#!/usr/bin/env python3
"""Create weakly labelled critic-discourse act data from source-linked Shamela candidates.

Labels are marker-family labels assigned by deterministic regex discovery. They are
NOT expert labels, verified critic attributions, case boundaries, or illal verdicts.
"""
import argparse, json, hashlib
from pathlib import Path
from collections import Counter

def split_for_book(book):
    h=int(hashlib.sha256(str(book).encode("utf-8")).hexdigest()[:8],16)%100
    return "train" if h<80 else ("validation" if h<90 else "test")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    rows=[]; seen=set(); counts=Counter(); splits=Counter()
    with a.input.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip(): continue
            r=json.loads(line)
            text=r.get("candidate_text","").strip()
            label=r.get("marker_family")
            if not text or not label: continue
            # Keep overlapping identical snippets only once per marker family.
            key=(r.get("source_id"),r.get("external_book_id"),r.get("external_page_id"),label,text)
            if key in seen: continue
            seen.add(key)
            book=r.get("external_book_id") or "unknown-book"
            split=split_for_book(book)
            row={"example_id":"critic-act-"+hashlib.sha256(repr(key).encode()).hexdigest()[:20],
                 "input_text":text,"label":label,"split":split,
                 "supervision_status":"weak_regex_marker_family",
                 "source_refs":[{"source_id":r.get("source_id"),"book_id":r.get("external_book_id"),
                   "page_id":r.get("external_page_id"),"volume":r.get("volume_label"),
                   "page":r.get("page_label"),"work_title":r.get("work_title"),
                   "author":r.get("author"),"canonical_url":r.get("canonical_url")}],
                 "marker":{"text":r.get("marker_text"),"start":r.get("marker_start"),"end":r.get("marker_end")},
                 "warning":"Weak label identifies the regex marker family only; it does not identify the speaker, prove attribution, or state a hadith-critical ruling."}
            rows.append(row); counts[label]+=1; splits[split]+=1
    labels=sorted(counts)
    if len(labels)<2 or not any(x["split"]=="train" for x in rows) or not any(x["split"]=="test" for x in rows):
        raise SystemExit(f"Insufficient distinct classes or book-level split coverage: labels={labels}, splits={dict(splits)}")
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open("w",encoding="utf-8") as f:
        for r in rows:f.write(json.dumps(r,ensure_ascii=False)+"\\n")
    report={"examples":len(rows),"labels":labels,"counts_by_label":dict(counts),
            "counts_by_split":dict(splits),"split_unit":"book_id (prevents pages from same book crossing splits)",
            "supervision":"weak regex marker-family labels, not human adjudication",
            "source_file":a.input.name,"output":a.output.name}
    a.output.with_suffix(".report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
