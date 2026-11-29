#!/usr/bin/env python3
"""Extract descriptive multi-route candidates from the public Hadith KG.

Discovery/indexing only: this is NOT an illal detector or hadith grader.
The source SQLite database is opened read-only and never modified.
"""
from __future__ import annotations
import argparse
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

REQUIRED = {"books", "hadiths", "sanads", "sanad_rawis", "rawis",
            "alems", "aqwal", "meaning_groups"}

def connect_readonly(path: Path) -> sqlite3.Connection:
    uri = "file:" + path.resolve().as_posix() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db

def rows_as_dicts(cursor):
    for row in cursor:
        yield dict(row)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--min-routes", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0, help="0 = all matching groups")
    args = ap.parse_args()
    if args.min_routes < 2:
        ap.error("--min-routes must be at least 2")
    if not args.source.is_file():
        ap.error("Source database not found: " + str(args.source))
    args.out.mkdir(parents=True, exist_ok=True)
    db = connect_readonly(args.source)
    tables = {r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    missing = REQUIRED - tables
    if missing:
        ap.error("Schema mismatch; missing tables: " + ", ".join(sorted(missing)))

    query = """
      SELECT COALESCE(s.group_id,h.group_id) AS group_id,
             COUNT(DISTINCT s.id) AS route_count,
             COUNT(DISTINCT h.id) AS hadith_count
      FROM sanads s JOIN hadiths h ON h.id=s.hadith_id
      WHERE COALESCE(s.group_id,h.group_id) IS NOT NULL
      GROUP BY COALESCE(s.group_id,h.group_id)
      HAVING COUNT(DISTINCT s.id)>=?
      ORDER BY route_count DESC, group_id
    """
    groups = list(rows_as_dicts(db.execute(query, (args.min_routes,))))
    if args.limit:
        groups = groups[:args.limit]
    gf_path = args.out / "candidate_groups.jsonl"
    rf_path = args.out / "candidate_routes.jsonl"

    with gf_path.open("w", encoding="utf-8") as gf, rf_path.open("w", encoding="utf-8") as rf:
        for group in groups:
            gid = group["group_id"]
            mg = db.execute(
                "SELECT id,nass,matn_no,is_qudsi,sahaba_qty,repeat_qty "
                "FROM meaning_groups WHERE id=?", (gid,)).fetchone()
            obj = dict(group)
            obj["meaning_group"] = dict(mg) if mg else None
            obj["source_database"] = "hadith-kg.db"
            obj["candidate_type"] = "multi_route_meaning_group"
            obj["warning"] = "مرشح استكشافي؛ لا يثبت اتحاد الواقعة ولا وجود علة."
            gf.write(json.dumps(obj, ensure_ascii=False) + "\n")

            routes = db.execute("""
              SELECT s.id AS sanad_id,s.hadith_id,s.matn_no AS sanad_grade_code,
                     s.matn AS sanad_grade,s.hukum,s.group_id,s.takhrij,
                     s.max_rank,s.length,h.book_id,b.name AS book_name,
                     b.author_name,h.no_inbook,h.page_no,h.type_no,
                     h.type AS hadith_type,h.matn_no AS hadith_grade_code,
                     h.matn AS hadith_grade,h.nass,h.matn_start,h.matn_end
              FROM sanads s JOIN hadiths h ON h.id=s.hadith_id
              JOIN books b ON b.id=h.book_id
              WHERE COALESCE(s.group_id,h.group_id)=?
              ORDER BY s.hadith_id,s.id
            """, (gid,))
            for route in rows_as_dicts(routes):
                members = list(rows_as_dicts(db.execute("""
                  SELECT sr.pos,sr.rawi_id,r.name,r.nickname,r.rank_no,r.rank,
                         r.tabaka,r.has_tadlis,r.has_ikhtilat,r.is_stub
                  FROM sanad_rawis sr LEFT JOIN rawis r ON r.id=sr.rawi_id
                  WHERE sr.sanad_id=? ORDER BY sr.pos
                """, (route["sanad_id"],))))
                route["narrators_source_order"] = members
                route["chain_signature_ids"] = [m["rawi_id"] for m in members]
                route["source_locator"] = {
                    "book_id": route["book_id"], "hadith_id": route["hadith_id"],
                    "hadith_number": route["no_inbook"], "page_number": route["page_no"],
                    "sanad_id": route["sanad_id"]}
                route["source_database"] = "hadith-kg.db"
                route["warning"] = (
                    "pos=0 هو مصنف الكتاب في هذا المصدر؛ لا يستنتج الاتصال "
                    "من صيغة الأداء ولا يصدر حكم نقدي.")
                rf.write(json.dumps(route, ensure_ascii=False) + "\n")

    counts = {t: db.execute('SELECT COUNT(*) FROM "'+t+'"').fetchone()[0]
              for t in sorted(REQUIRED)}
    report = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_path": str(args.source),
        "source_opened_read_only": True,
        "source_table_counts": counts,
        "candidate_group_count": len(groups),
        "min_routes": args.min_routes,
        "limit": args.limit,
        "outputs": [gf_path.name, rf_path.name],
        "limitations": [
            "No narrator identity merge is performed.",
            "No hadith grade is inferred.",
            "Source grading fields remain source assertions.",
            "Meaning groups are discovery units, not proof of one historical event.",
            "Consult and rerun the source DATA_REPORT.md audit for this exact DB revision."
        ]}
    (args.out / "ingest_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    db.close()
    print(json.dumps({"candidate_groups": len(groups),
                      "output_directory": str(args.out.resolve())},
                     ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
