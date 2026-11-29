#!/usr/bin/env python3
"""Create weakly labelled critic-discourse data with deterministic book-level stratification.

Labels are regex marker families, not expert judgments, critic identities, case
boundaries, or illal verdicts. No book is allowed to cross dataset splits.
"""
import argparse, json, hashlib, random
from pathlib import Path
from collections import Counter, defaultdict

RATIOS={"train":0.80,"validation":0.10,"test":0.10}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--seed",type=int,default=20261129)
    a=p.parse_args()
    rng=random.Random(a.seed)
    seen=set(); books=defaultdict(list); counts=Counter()
    with a.input.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip(): continue
            r=json.loads(line); text=r.get("candidate_text","").strip(); label=r.get("marker_family")
            if not text or not label: continue
            key=(r.get("source_id"),r.get("external_book_id"),r.get("external_page_id"),label,text)
            if key in seen: continue
            seen.add(key)
            book=str(r.get("external_book_id") or "unknown-book")
            row={"example_id":"critic-act-"+hashlib.sha256(repr(key).encode()).hexdigest()[:20],
                 "input_text":text,"label":label,"supervision_status":"weak_regex_marker_family",
                 "source_refs":[{"source_id":r.get("source_id"),"book_id":r.get("external_book_id"),
                   "page_id":r.get("external_page_id"),"volume":r.get("volume_label"),
                   "page":r.get("page_label"),"work_title":r.get("work_title"),
                   "author":r.get("author"),"canonical_url":r.get("canonical_url")}],
                 "marker":{"text":r.get("marker_text"),"start":r.get("marker_start"),"end":r.get("marker_end")},
                 "warning":"Weak label identifies the regex marker family only; it does not identify the speaker, prove attribution, or state a hadith-critical ruling."}
            books[book].append(row); counts[label]+=1
    labels=sorted(counts)
    if len(labels)<2: raise SystemExit("Need at least two marker families")
    book_labels={b:Counter(x["label"] for x in rs) for b,rs in books.items()}
    label_books=Counter(label for b,cs in book_labels.items() for label,n in cs.items() if n)
    # Rare-label books are placed first; group-level greedy assignment minimizes
    # deviation from the desired per-label and total split sizes.
    group_keys=list(books); rng.shuffle(group_keys)
    group_keys.sort(key=lambda b:(min(label_books[l] for l in book_labels[b]),
                                  -sum(label_books[l] == 1 for l in book_labels[b]),
                                  -len(books[b])))
    target={s:{l:counts[l]*ratio for l in labels} for s,ratio in RATIOS.items()}
    target_total={s:sum(counts.values())*ratio for s,ratio in RATIOS.items()}
    assigned={s:Counter() for s in RATIOS}; totals=Counter(); book_split={}
    def cost(split_name, group):
        score=0.0
        for s in RATIOS:
            for l in labels:
                v=assigned[s][l]+(group[l] if s==split_name else 0)
                d=v-target[s][l]
                score += d*d/(target[s][l]+1.0)
            v=totals[s]+(sum(group.values()) if s==split_name else 0)
            d=v-target_total[s]
            score += 0.15*d*d/(target_total[s]+1.0)
        return score
    for b in group_keys:
        g=book_labels[b]
        best=min(RATIOS,key=lambda s:(cost(s,g),s))
        book_split[b]=best; assigned[best].update(g); totals[best]+=sum(g.values())
    # Ensure all three splits exist if at least three source books are available.
    for missing in [s for s in RATIOS if s not in set(book_split.values())]:
        donor=max((b for b in group_keys if sum(1 for v in book_split.values() if v==book_split[b])>1),
                  key=lambda b:len(books[b]),default=None)
        if donor is not None:
            old=book_split[donor]; book_split[donor]=missing
            assigned[old].subtract(book_labels[donor]); assigned[missing].update(book_labels[donor])
            totals[old]-=sum(book_labels[donor].values()); totals[missing]+=sum(book_labels[donor].values())
    rows=[]
    for b,rs in books.items():
        for r in rs:r["split"]=book_split[b]; rows.append(r)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open("w",encoding="utf-8") as f:
        for r in rows:f.write(json.dumps(r,ensure_ascii=False)+"\n")
    split_counts={s:dict(assigned[s]) for s in RATIOS}
    report={"examples":len(rows),"books":len(books),"labels":labels,"counts_by_label":dict(counts),
      "counts_by_split":{s:sum(assigned[s].values()) for s in RATIOS},
      "label_counts_by_split":split_counts,"books_by_split":dict(Counter(book_split.values())),
      "books_per_label":dict(label_books),"split_unit":"book_id; no book crosses splits",
      "split_method":"deterministic greedy group stratification by marker-family counts",
      "supervision":"weak regex marker-family labels, not human adjudication",
      "source_file":a.input.name,"output":a.output.name}
    a.output.with_suffix(".report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
