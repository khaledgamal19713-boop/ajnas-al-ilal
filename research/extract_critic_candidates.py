#!/usr/bin/env python3
"""Discover candidate critic-question/answer passages without asserting case boundaries.

The extractor records exact marker offsets and source page references. It does not
create illal_cases, assign a critic, parse a verdict, or claim that a marker is
itself a hadith-critical issue. Human review is mandatory.
"""
import argparse, json, re, sqlite3
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

VERSION = "critic-markers-v1"
PATTERNS = [
    ("question_to_father", r"سألت\s+(?:أبي|أبا(?:\s+زرعة|\s+حاتم)?)"),
    ("question_to_critic", r"سألت\s+(?:أحمد|أبا\s+زرعة|أبا\s+حاتم|البخاري|الترمذي|الدارقطني)"),
    ("asked_critic", r"سُئِلَ?\s+(?:أبي|أحمد|أبو\s+زرعة|أبو\s+حاتم|البخاري|الترمذي|الدارقطني)"),
    ("heard_critic", r"سمعت\s+(?:أبي|أحمد|أبا\s+زرعة|أبا\s+حاتم|البخاري|الترمذي|الدارقطني)"),
    ("question_dialogue", r"(?:قلت\s+لأبي|قلت\s+لأحمد|قلت\s+لأبي\s+زرعة|قلت\s+لأبي\s+حاتم)"),
    ("explicit_criticism", r"(?:ليس\s+بشيء|منكر\s+الحديث|لا\s+يصح|وهم\s+فيه|أخطأ\s+فيه|الصواب\s+عنده|المحفوظ\s+عن)"),
]
COMPILED=[(family,re.compile(pattern)) for family,pattern in PATTERNS]

def find_candidates(text, window_chars):
    found=[]
    for family,rx in COMPILED:
        for m in rx.finditer(text):
            start=max(0,m.start()-window_chars//2)
            end=min(len(text),m.end()+window_chars//2)
            found.append({"family":family,"marker":m.group(0),
                          "start":m.start(),"end":m.end(),
                          "window_start":start,"window_end":end})
    found.sort(key=lambda x:(x["start"],x["end"],x["family"]))
    return found

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db",required=True,type=Path)
    ap.add_argument("--out",type=Path,default=None,help="JSON report path")
    ap.add_argument("--jsonl",type=Path,default=None,help="Export candidate records with source locators")
    ap.add_argument("--window-chars",type=int,default=1400)
    ap.add_argument("--limit-passages",type=int,default=0)
    args=ap.parse_args()
    if not args.db.is_file(): ap.error("Research database not found")
    if args.window_chars<200: ap.error("--window-chars must be >= 200")
    db=sqlite3.connect(args.db)
    db.execute("PRAGMA foreign_keys=ON")
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "text_mining_candidates" not in tables: ap.error("Run research/init_db.py to apply migrations")
    sql="""SELECT p.passage_id,p.text_original,p.external_book_id,p.external_page_id,
                  p.volume_label,p.page_label,w.work_title,w.author,s.source_id
           FROM source_passages p JOIN source_witnesses w ON w.witness_id=p.witness_id
           JOIN source_registry s ON s.source_id=w.source_id
           ORDER BY p.passage_id"""
    cur=db.execute(sql)
    counts=Counter(); processed=0
    for row in cur:
        pid,text,book,page,vol,pageno,title,author,source=row
        processed+=1
        if args.limit_passages and processed>args.limit_passages: break
        matches=find_candidates(text or "",args.window_chars)
        for x in matches:
            snippet=(text or "")[x["window_start"]:x["window_end"]]
            db.execute("""INSERT OR IGNORE INTO text_mining_candidates
              (passage_id,marker_family,marker_text,marker_start,marker_end,
               window_start,window_end,candidate_text,extractor_version)
              VALUES(?,?,?,?,?,?,?,?,?)""",
              (pid,x["family"],x["marker"],x["start"],x["end"],
               x["window_start"],x["window_end"],snippet,VERSION))
            counts[x["family"]]+=1
    db.commit()
    total=db.execute("SELECT COUNT(*) FROM text_mining_candidates").fetchone()[0]
    pending=db.execute("SELECT COUNT(*) FROM text_mining_candidates WHERE review_status='pending'").fetchone()[0]
    if args.jsonl:
        args.jsonl.parent.mkdir(parents=True,exist_ok=True)
        export_sql = """SELECT c.candidate_id,c.marker_family,c.marker_text,c.marker_start,c.marker_end,
          c.window_start,c.window_end,c.candidate_text,c.review_status,
          p.external_book_id,p.external_page_id,p.volume_label,p.page_label,
          w.work_title,w.author,s.source_id,s.canonical_url
          FROM text_mining_candidates c
          JOIN source_passages p ON p.passage_id=c.passage_id
          JOIN source_witnesses w ON w.witness_id=p.witness_id
          JOIN source_registry s ON s.source_id=w.source_id
          ORDER BY c.candidate_id"""
        with args.jsonl.open("w",encoding="utf-8") as out:
            export_cursor=db.execute(export_sql)
            columns=[d[0] for d in export_cursor.description]
            for rec in export_cursor:
                out.write(json.dumps(dict(zip(columns,rec)),ensure_ascii=False)+"\\n")
    report={"extractor_version":VERSION,"passages_scanned":min(processed,args.limit_passages) if args.limit_passages else processed,
            "marker_hits_seen":sum(counts.values()),"candidate_records_total":total,
            "pending_review_total":pending,"hits_by_marker_family":dict(counts),
            "created_at_utc":datetime.now(timezone.utc).isoformat(),
            "warning":"Marker hits are discovery leads, not verified illal cases or critic verdicts."}
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    db.close()

if __name__=="__main__": main()
