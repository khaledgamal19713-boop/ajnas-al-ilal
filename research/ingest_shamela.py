#!/usr/bin/env python3
"""Ingest Shamela4 per-book pages.jsonl into the provenance-first SQLite corpus.

Original body and footnotes are retained verbatim. Hidden books are skipped unless
--include-hidden is explicitly supplied. No normalization or hadith judgement occurs.
"""
import argparse, hashlib, json, sqlite3
from pathlib import Path
from datetime import datetime, timezone

SOURCE_ID="shamela4_full_db_2026"
SOURCE_URL="https://huggingface.co/datasets/AuthenticIlm/Shamela4_Full_DB"

def dump_json(value):
    if value is None: return None
    return json.dumps(value,ensure_ascii=False)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path,help="Local root containing category/book/pages.jsonl")
    p.add_argument("--db",required=True,type=Path,help="Research DB initialized with research/schema.sql")
    p.add_argument("--include-hidden",action="store_true")
    p.add_argument("--limit-books",type=int,default=0)
    a=p.parse_args()
    if not a.root.is_dir(): p.error("Shamela root directory not found")
    if not a.db.is_file(): p.error("Research DB not found; run research/init_db.py first")
    db=sqlite3.connect(a.db)
    db.execute("PRAGMA foreign_keys=ON")
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required={"source_registry","source_witnesses","source_passages","passage_aux"}
    if required-tables: p.error("Missing schema tables: "+", ".join(sorted(required-tables)))
    now=datetime.now(timezone.utc).isoformat()
    db.execute("""INSERT OR IGNORE INTO source_registry
      (source_id,title,source_type,canonical_url,license_label,snapshot_revision,retrieved_at_utc,notes)
      VALUES(?,?,?,?,?,?,?,?)""",
      (SOURCE_ID,"Shamela4 Full DB","full_text_library",SOURCE_URL,
       "Dataset card: MIT; underlying editions and digitization rights require separate review",
       "shamela4_full_extraction_pg_2026_04_26",now,
       "Raw book text; preserve edition metadata and hidden-book restrictions."))

    page_files=sorted(a.root.rglob("pages.jsonl"))
    if a.limit_books: page_files=page_files[:a.limit_books]
    total_pages=0; total_books=0; skipped_hidden=0; errors=[]
    for pages_path in page_files:
        meta_path=pages_path.with_name("book_metadata.json")
        if not meta_path.exists():
            errors.append({"file":str(pages_path),"error":"missing book_metadata.json"})
            continue
        try:
            meta=json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append({"file":str(meta_path),"error":str(exc)})
            continue
        if meta.get("is_hidden") and not a.include_hidden:
            skipped_hidden+=1
            continue
        title=meta.get("title_ar") or pages_path.parent.name
        author=meta.get("main_author_name_ar")
        book_id=str(meta.get("book_id"))
        db.execute("""INSERT OR IGNORE INTO source_witnesses
          (source_id,external_book_id,work_title,author,publisher,edition_statement,volume_count,digital_url,
           witness_type,verification_status,notes)
          VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
          (SOURCE_ID,book_id,title,author,None,meta.get("betaka_text"),
           meta.get("volume_count_observed") or None,SOURCE_URL,
           "digital_text","unverified","category="+str(meta.get("category_name_ar"))))
        witness_id=db.execute(
            "SELECT witness_id FROM source_witnesses WHERE source_id=? AND external_book_id=?",
            (SOURCE_ID,book_id)).fetchone()[0]
        total_books+=1
        with pages_path.open(encoding="utf-8") as stream:
            for line_no,line in enumerate(stream,1):
                if not line.strip(): continue
                try: page=json.loads(line)
                except Exception as exc:
                    errors.append({"file":str(pages_path),"line":line_no,"error":str(exc)})
                    continue
                body=page.get("body")
                if body is None: body=""
                if not isinstance(body,str):
                    errors.append({"file":str(pages_path),"line":line_no,"error":"body is not text"})
                    continue
                digest=hashlib.sha256(body.encode("utf-8")).hexdigest()
                book_key=str(meta.get("book_id"))
                page_key=str(page.get("page_id"))
                db.execute("""INSERT OR IGNORE INTO source_passages
                  (witness_id,external_book_id,external_page_id,volume_label,page_label,
                   text_original,text_sha256,extraction_method,review_status)
                  VALUES(?,?,?,?,?,?,?,?,?)""",
                  (witness_id,book_key,page_key,
                   str(page.get("part")) if page.get("part") is not None else None,
                   str(page.get("page_num")) if page.get("page_num") is not None else None,
                   body,digest,"shamela4_pages_jsonl","machine_extracted"))
                passage_id=db.execute(
                    "SELECT passage_id FROM source_passages WHERE witness_id=? AND external_book_id=? AND external_page_id=?",
                    (witness_id,book_key,page_key)).fetchone()[0]
                db.execute("""INSERT OR REPLACE INTO passage_aux
                  (passage_id,page_order,shamela_page_id,footnotes_original,hints_json,
                   services_raw_json,source_relative_path)
                  VALUES(?,?,?,?,?,?,?)""",
                  (passage_id,page.get("sequence_num"),
                   str(page.get("shamela_page_id")) if page.get("shamela_page_id") is not None else None,
                   page.get("footnotes"),dump_json(page.get("hints")),
                   dump_json(page.get("services_raw")),
                   str(pages_path.relative_to(a.root))))
                total_pages+=1
        db.commit()
    db.close()
    report={"source_id":SOURCE_ID,"books_ingested":total_books,"pages_ingested":total_pages,
            "hidden_books_skipped":skipped_hidden,"errors":errors,
            "include_hidden":a.include_hidden,
            "created_at_utc":datetime.now(timezone.utc).isoformat(),
            "text_policy":"Original body and footnotes preserved; no normalization or adjudication."}
    report_path=a.db.with_name("shamela_ingest_report.json")
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if errors: raise SystemExit(1)

if __name__=="__main__": main()
