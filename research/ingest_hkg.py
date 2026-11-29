#!/usr/bin/env python3
"""Stream descriptive multi-route candidates from the public Hadith KG.

Discovery/indexing only: NOT an illal detector or hadith grader.
Source SQLite is read-only. Rows are streamed in one ordered join to avoid
hundreds of thousands of per-route database round trips.
"""
from __future__ import annotations
import argparse, json, sqlite3
from pathlib import Path
from datetime import datetime, timezone

REQUIRED={"books","hadiths","sanads","sanad_rawis","rawis","alems","aqwal","meaning_groups"}

def connect_readonly(path:Path)->sqlite3.Connection:
    uri="file:"+path.resolve().as_posix()+"?mode=ro"
    db=sqlite3.connect(uri,uri=True)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db

def rows_as_dicts(cursor):
    for row in cursor:
        yield dict(row)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source",required=True,type=Path)
    ap.add_argument("--out",required=True,type=Path)
    ap.add_argument("--min-routes",type=int,default=2)
    ap.add_argument("--limit",type=int,default=0,help="0 = all matching groups")
    args=ap.parse_args()
    if args.min_routes<2: ap.error("--min-routes must be at least 2")
    if not args.source.is_file(): ap.error("Source database not found: "+str(args.source))
    args.out.mkdir(parents=True,exist_ok=True)
    db=connect_readonly(args.source)
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing=REQUIRED-tables
    if missing: ap.error("Schema mismatch; missing tables: "+", ".join(sorted(missing)))

    group_sql="""
      SELECT COALESCE(s.group_id,h.group_id) AS group_id,
             COUNT(DISTINCT s.id) AS route_count,
             COUNT(DISTINCT h.id) AS hadith_count
      FROM sanads s JOIN hadiths h ON h.id=s.hadith_id
      WHERE COALESCE(s.group_id,h.group_id) IS NOT NULL
      GROUP BY COALESCE(s.group_id,h.group_id)
      HAVING COUNT(DISTINCT s.id)>=?
      ORDER BY route_count DESC,group_id
    """
    groups=list(rows_as_dicts(db.execute(group_sql,(args.min_routes,))))
    if args.limit: groups=groups[:args.limit]
    selected=[g["group_id"] for g in groups]
    gf_path=args.out/"candidate_groups.jsonl"
    rf_path=args.out/"candidate_routes.jsonl"

    with gf_path.open("w",encoding="utf-8") as gf:
        for g in groups:
            mg=db.execute("SELECT id,nass,matn_no,is_qudsi,sahaba_qty,repeat_qty "
                          "FROM meaning_groups WHERE id=?",(g["group_id"],)).fetchone()
            obj=dict(g)
            obj["meaning_group"]=dict(mg) if mg else None
            obj["source_database"]="hadith-kg.db"
            obj["candidate_type"]="multi_route_meaning_group"
            obj["warning"]="مرشح استكشافي؛ لا يثبت اتحاد الواقعة ولا وجود علة."
            gf.write(json.dumps(obj,ensure_ascii=False)+"\n")

    # A temporary key table avoids SQLite's bind-variable limit and enables one
    # ordered streaming join over every selected chain and its narrator links.
    db.execute("CREATE TEMP TABLE selected_groups(group_id INTEGER PRIMARY KEY)")
    db.executemany("INSERT INTO selected_groups VALUES(?)",((x,) for x in selected))
    route_sql="""
      SELECT COALESCE(s.group_id,h.group_id) AS selected_group_id,
             s.id AS sanad_id,s.hadith_id,s.matn_no AS sanad_grade_code,
             s.matn AS sanad_grade,s.hukum,s.group_id,s.takhrij,s.max_rank,s.length,
             h.book_id,b.name AS book_name,b.author_name,h.no_inbook,h.page_no,
             h.type_no,h.type AS hadith_type,h.matn_no AS hadith_grade_code,
             h.matn AS hadith_grade,h.nass,h.matn_start,h.matn_end,
             sr.pos AS narrator_pos,sr.rawi_id,r.name AS narrator_name,
             r.nickname AS narrator_nickname,r.rank_no AS narrator_rank_no,
             r.rank AS narrator_rank,r.tabaka AS narrator_tabaka,
             r.has_tadlis AS narrator_has_tadlis,r.has_ikhtilat AS narrator_has_ikhtilat,
             r.is_stub AS narrator_is_stub
      FROM sanads s JOIN hadiths h ON h.id=s.hadith_id
      JOIN books b ON b.id=h.book_id
      JOIN selected_groups sg ON sg.group_id=COALESCE(s.group_id,h.group_id)
      LEFT JOIN sanad_rawis sr ON sr.sanad_id=s.id
      LEFT JOIN rawis r ON r.id=sr.rawi_id
      ORDER BY selected_group_id,s.id,sr.pos
    """
    route_count=0
    with rf_path.open("w",encoding="utf-8") as rf:
        cur=db.execute(route_sql)
        current=None
        members=[]
        def flush():
            nonlocal route_count,current,members
            if current is None: return
            current["narrators_source_order"]=members
            current["chain_signature_ids"]=[m["rawi_id"] for m in members]
            current["source_locator"]={
                "book_id":current["book_id"],"hadith_id":current["hadith_id"],
                "hadith_number":current["no_inbook"],"page_number":current["page_no"],
                "sanad_id":current["sanad_id"]}
            current["source_database"]="hadith-kg.db"
            current["warning"]=("pos=0 هو مصنف الكتاب في هذا المصدر؛ لا يستنتج الاتصال "
                                "من صيغة الأداء ولا يصدر حكم نقدي.")
            rf.write(json.dumps(current,ensure_ascii=False)+"\n")
            route_count+=1
        for row in cur:
            row=dict(row)
            sid=row["sanad_id"]
            if current is None or current["sanad_id"]!=sid:
                flush()
                members=[]
                current={k:v for k,v in row.items() if not k.startswith("narrator_")
                         and k not in ("narrator_pos","rawi_id","selected_group_id")}
                current["selected_group_id"]=row["selected_group_id"]
            if row["narrator_pos"] is not None:
                members.append({
                    "pos":row["narrator_pos"],"rawi_id":row["rawi_id"],
                    "name":row["narrator_name"],"nickname":row["narrator_nickname"],
                    "rank_no":row["narrator_rank_no"],"rank":row["narrator_rank"],
                    "tabaka":row["narrator_tabaka"],
                    "has_tadlis":row["narrator_has_tadlis"],
                    "has_ikhtilat":row["narrator_has_ikhtilat"],
                    "is_stub":row["narrator_is_stub"]})
        flush()

    counts={t:db.execute('SELECT COUNT(*) FROM "'+t+'"').fetchone()[0] for t in sorted(REQUIRED)}
    report={
      "created_at_utc":datetime.now(timezone.utc).isoformat(),
      "source_path":str(args.source),"source_opened_read_only":True,
      "source_table_counts":counts,"candidate_group_count":len(groups),
      "extracted_route_count":route_count,"min_routes":args.min_routes,"limit":args.limit,
      "outputs":[gf_path.name,rf_path.name],
      "limitations":[
        "No narrator identity merge is performed.",
        "No hadith grade is inferred.",
        "Source grading fields remain source assertions.",
        "Meaning groups are discovery units, not proof of one historical event.",
        "Consult and rerun the source DATA_REPORT.md audit for this exact DB revision."
      ]}
    (args.out/"ingest_report.json").write_text(
        json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    db.close()
    print(json.dumps({"candidate_groups":len(groups),"extracted_routes":route_count,
                      "output_directory":str(args.out.resolve())},ensure_ascii=False,indent=2))

if __name__=="__main__": main()
