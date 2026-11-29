#!/usr/bin/env python3
"""Build source-linked weak-supervision examples for isnad mention extraction.

Only single-chain hadiths whose inline narrator IDs exactly match the ordered
chain (excluding the collection author) are emitted. This is NOT expert-adjudicated
illal reasoning data and is rejected by the main fine-tuning validator until reviewed.
"""
import argparse, hashlib, json, sqlite3, re, unicodedata
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

class GroupedCursor:
    def __init__(self,cursor):
        self.it=iter(cursor)
        self.pending=next(self.it,None)
    def take(self,key):
        while self.pending is not None and self.pending[0] < key:
            self.pending=next(self.it,None)
        if self.pending is None or self.pending[0] != key:
            return []
        out=[]
        while self.pending is not None and self.pending[0] == key:
            out.append(tuple(self.pending))
            self.pending=next(self.it,None)
        return out

def stable_split(group_key):
    n=int(hashlib.sha256(str(group_key).encode("utf-8")).hexdigest()[:8],16)%100
    return "train" if n<90 else ("validation" if n<95 else "test")


def normalised_text_hash(text):
    text = unicodedata.normalize("NFC", re.sub(r"\\s+", " ", text or "").strip())
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None

class SplitComponents:
    """Union meaning-group keys that share an identical normalized source text."""
    def __init__(self):
        self.parent = {}

    def add(self, key):
        self.parent.setdefault(key, key)

    def find(self, key):
        self.add(key)
        root = key
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[key] != key:
            nxt = self.parent[key]
            self.parent[key] = root
            key = nxt
        return root

    def union(self, left, right):
        a, b = self.find(left), self.find(right)
        if a == b:
            return
        lo, hi = sorted((a, b))
        self.parent[hi] = lo

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--limit",type=int,default=0)
    a=p.parse_args()
    if not a.source.is_file(): p.error("Source DB not found")
    a.out.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect("file:"+a.source.resolve().as_posix()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required={"hadiths","hadith_rawis","sanads","sanad_rawis","books"}
    if required-tables: p.error("Missing tables: "+", ".join(sorted(required-tables)))

    db.execute("CREATE TEMP TABLE single_sanads(hadith_id INTEGER PRIMARY KEY,sanad_id INTEGER NOT NULL)")
    db.execute("""INSERT INTO single_sanads
      SELECT hadith_id,MIN(id) FROM sanads GROUP BY hadith_id HAVING COUNT(*)=1""")
    hadith_sql = """SELECT h.id,h.book_id,b.name AS book_name,h.no_inbook,
        h.page_no,h.group_id,h.nass,s.sanad_id
      FROM single_sanads s JOIN hadiths h ON h.id=s.hadith_id
      JOIN books b ON b.id=h.book_id ORDER BY h.id"""

    # Prevent leakage when the exact same text occurs under different source
    # meaning_group_id values (e.g. parallel entries in two collections).
    components = SplitComponents()
    first_case_by_text = {}
    duplicate_text_links = 0
    for h in db.execute(hadith_sql):
        hid = h["id"]
        key = ("group:" + str(h["group_id"])) if h["group_id"] is not None else ("hadith:" + str(hid))
        components.add(key)
        text_hash = normalised_text_hash(h["nass"] or "")
        if text_hash:
            prior = first_case_by_text.setdefault(text_hash, key)
            if prior != key:
                components.union(prior, key)
                duplicate_text_links += 1
    hadiths=db.execute(hadith_sql)
    mentions=GroupedCursor(db.execute("""SELECT hr.hadith_id,hr.seq,hr.rawi_id,hr.start,hr.end
      FROM hadith_rawis hr JOIN single_sanads s ON s.hadith_id=hr.hadith_id
      ORDER BY hr.hadith_id,hr.seq"""))
    chains=GroupedCursor(db.execute("""SELECT s.hadith_id,sr.pos,sr.rawi_id
      FROM single_sanads s JOIN sanad_rawis sr ON sr.sanad_id=s.sanad_id
      WHERE sr.pos>0 ORDER BY s.hadith_id,sr.pos"""))

    counts=Counter()
    with a.out.open("w",encoding="utf-8") as out:
        for idx,h in enumerate(hadiths,1):
            hid=h["id"]
            ms=mentions.take(hid)
            cs=chains.take(hid)
            counts["single_chain_hadiths_seen"]+=1
            if not cs or not ms:
                counts["missing_chain_or_mentions"]+=1
                continue
            mention_ids=[m[2] for m in ms]
            chain_ids=[c[2] for c in cs]
            if any(x is None for x in mention_ids) or mention_ids!=chain_ids:
                counts["sequence_mismatch_or_null_id"]+=1
                continue
            text=h["nass"] or ""
            spans=[]
            valid=True
            for seq,m in enumerate(ms):
                _,_,rid,start,end=m
                if start is None or end is None or start<0 or end<=start or end>len(text):
                    valid=False; break
                mention_text=text[start:end]
                if not mention_text.strip():
                    valid=False; break
                spans.append({"sequence":seq,"narrator_id":rid,
                              "mention_text":mention_text,"start":start,"end":end})
            if not valid:
                counts["invalid_text_span"]+=1
                continue
            case_key=("group:"+str(h["group_id"])) if h["group_id"] is not None else ("hadith:"+str(hid))
            component_key=components.find(case_key)
            split=stable_split(component_key)
            target={"narrator_mentions":spans,
                    "chain_narrator_ids_author_to_sahabi":chain_ids,
                    "source_chain_excludes_collection_author":True}
            row={
              "example_id":"hkg-single-chain-"+str(hid),
              "case_id":component_key,
              "split":split,
              "adjudication_status":"source_structured_annotation",
              "supervision_status":"source_linked_weak_supervision",
              "task":"isnad_mention_span_extraction",
              "source_refs":[f"hadith-kg.db/book/{h['book_id']}/hadith/{hid}/number/{h['no_inbook']}/page/{h['page_no']}/sanad/{h['sanad_id']}"],
              "input_text":text,
              "target":target,
              "messages":[
                {"role":"system","content":"استخرج مواضع أسماء الرواة كما تظهر حرفيًا في النص. لا تحكم على الاتصال أو الصحة ولا تستنتج راويا غير مذكور."},
                {"role":"user","content":"استخرج أسماء الرواة في الإسناد من النص التالي، بالترتيب، مع مواضع البداية والنهاية ومعرف الراوي المرجعي عند توفره:\n"+text},
                {"role":"assistant","content":json.dumps(target,ensure_ascii=False)}
              ],
              "source_metadata":{"database":"Hadith Knowledge Graph","book_id":h["book_id"],
                "book_name":h["book_name"],"hadith_id":hid,"hadith_number":h["no_inbook"],
                "page_number":h["page_no"],"sanad_id":h["sanad_id"],"meaning_group_id":h["group_id"]},
              "warning":"وسم آلي مرتبط ببنية المصدر؛ ليس تحكيمًا بشريًا ولا يصلح مباشرة لتدريب حكم العلل."
            }
            out.write(json.dumps(row,ensure_ascii=False)+"\n")
            counts["exact_sequence_matches_emitted"]+=1
            counts["split_"+split]+=1
            if a.limit and counts["exact_sequence_matches_emitted"]>=a.limit: break
    report={"created_at_utc":datetime.now(timezone.utc).isoformat(),
      "source":str(a.source),"examples_emitted":counts["exact_sequence_matches_emitted"],
      "counts":dict(counts),"output":a.out.name,
      "split_method":"stable SHA-256 bucket on connected components of meaning_group_id and exact NFC/whitespace-normalized input_text; hadith_id fallback",
      "duplicate_text_component_links":duplicate_text_links,
      "split_components":len({components.find(k) for k in components.parent}),
      "supervision":"source-linked weak supervision; NOT human verified",
      "training_gate":"Main train_lora.py validator intentionally rejects this data until expert review.",
      "limitations":["Single-chain hadiths only.","Exact narrator-ID sequence match required.",
        "Source offsets and narrator IDs are inherited from the dataset and need audit.",
        "This task trains extraction behavior, not hadith criticism or illal adjudication."]}
    report_path=a.out.with_suffix(a.out.suffix+".report.json")
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    db.close()

if __name__=="__main__": main()
