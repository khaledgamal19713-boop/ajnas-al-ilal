#!/usr/bin/env python3
"""Import only explicitly accepted human-reviewed candidate anchors into illal_cases.

This creates a case shell linked to the original page; it does not transcribe a
critic statement, identify a hadith, infer an illah, or adjudicate a verdict.
"""
import argparse, json, sqlite3
from pathlib import Path
from datetime import datetime, timezone

ALLOWED_ROLES={"question","narration","critic_response","commentary","cross_reference","edition_variant"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db",required=True,type=Path)
    ap.add_argument("--input",required=True,type=Path)
    ap.add_argument("--actor",default="review-import")
    args=ap.parse_args()
    if not args.db.is_file(): ap.error("Research database not found")
    if not args.input.is_file(): ap.error("Review JSONL not found")
    db=sqlite3.connect(args.db)
    db.execute("PRAGMA foreign_keys=ON")
    imported=skipped=0; errors=[]
    now=datetime.now(timezone.utc).isoformat()
    for line_no,line in enumerate(args.input.read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        try: row=json.loads(line)
        except Exception as exc:
            errors.append(f"line {line_no}: invalid JSON: {exc}"); continue
        review=row.get("review") or {}
        if review.get("review_status")!="accepted_as_case":
            skipped+=1; continue
        reviewer=(review.get("reviewer") or "").strip()
        if not reviewer:
            errors.append(f"line {line_no}: accepted candidate has no reviewer"); continue
        role=review.get("passage_role") or "question"
        if role not in ALLOWED_ROLES:
            errors.append(f"line {line_no}: invalid passage_role {role}"); continue
        cid=row.get("candidate_id")
        if cid is None:
            errors.append(f"line {line_no}: missing candidate_id"); continue
        try:
            db.execute("BEGIN")
            existing=db.execute("SELECT case_id FROM candidate_case_links WHERE candidate_id=?",(cid,)).fetchone()
            if existing:
                skipped+=1; db.rollback(); continue
            candidate=db.execute("""SELECT c.passage_id,c.marker_text,c.candidate_text,
                    p.external_book_id,p.external_page_id,w.work_title
                FROM text_mining_candidates c
                JOIN source_passages p ON p.passage_id=c.passage_id
                JOIN source_witnesses w ON w.witness_id=p.witness_id
                WHERE c.candidate_id=?""",(cid,)).fetchone()
            if not candidate:
                raise ValueError(f"candidate_id {cid} not found in database")
            passage_id,marker,snippet,book_id,page_id,title=candidate
            case_title=(row.get("case_title") or "").strip() or f"مرشح من {title} — {marker}"
            note=(review.get("note") or "").strip()
            case_notes=json.dumps({"candidate_id":cid,"reviewer":reviewer,
                "review_note":note,"source_book_id":book_id,"source_page_id":page_id,
                "candidate_snippet":snippet},ensure_ascii=False)
            cur=db.execute("""INSERT INTO illal_cases
                (canonical_title,source_passage_id,case_status,notes)
                VALUES(?,?, 'candidate', ?)""",(case_title,passage_id,case_notes))
            case_id=cur.lastrowid
            db.execute("INSERT INTO case_passages(case_id,passage_id,passage_role) VALUES(?,?,?)",
                       (case_id,passage_id,role))
            db.execute("""INSERT INTO candidate_case_links
                (candidate_id,case_id,imported_by,imported_at_utc) VALUES(?,?,?,?)""",
                (cid,case_id,reviewer,now))
            db.execute("""UPDATE text_mining_candidates
                SET review_status='accepted_as_case',reviewer=?,review_note=?
                WHERE candidate_id=?""",(reviewer,note,cid))
            db.execute("""INSERT INTO annotation_reviews
                (object_type,object_id,reviewer,decision,correction_json,rationale,reviewed_at_utc)
                VALUES('text_mining_candidate',?,?, 'accept', ?, ?, ?)""",
                (cid,reviewer,json.dumps({"case_id":case_id,"passage_role":role},ensure_ascii=False),note,now))
            db.commit(); imported+=1
        except Exception as exc:
            db.rollback(); errors.append(f"line {line_no}: {exc}")
    db.close()
    report={"imported_cases":imported,"skipped_rows":skipped,"errors":errors,
            "note":"Imported records are candidate case shells, not verified hadith-critical judgments."}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if errors: raise SystemExit(1)

if __name__=="__main__": main()
