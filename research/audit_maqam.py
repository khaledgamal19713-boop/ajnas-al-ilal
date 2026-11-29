#!/usr/bin/env python3
"""Audit the pinned MAQAM Quranic Arabic morphology CSV release."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

KEYS = {"surah_index", "verse_index", "word_index"}
BASE_FEATURES = {"lex", "pos"}
SPLITS = [
    "Q_Train_imlaay.csv", "Q_Tune_imlaay.csv",
    "Q_Train_uthmani.csv", "Q_Tune_uthmani.csv",
    "MAQAM_Gold_data.csv", "MAQAM Dataset.csv",
]


def required_for(name):
    if name == "MAQAM Dataset.csv":
        return KEYS | BASE_FEATURES | {"root", "tanzil_imlaay", "tanzil_uthmani"}
    if name == "MAQAM_Gold_data.csv":
        return KEYS | BASE_FEATURES | {"word", "root"}
    return KEYS | BASE_FEATURES | {"word"}


def inspect_csv(path):
    digest = hashlib.sha256()
    with path.open("rb") as raw:
        for chunk in iter(lambda: raw.read(1024 * 1024), b""):
            digest.update(chunk)
    unique_words, unique_roots, unique_lemmas, unique_pos, unique_keys = set(), set(), set(), set(), set()
    duplicate_keys = 0
    missing = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        required_missing = sorted(required_for(path.name) - set(columns))
        if required_missing:
            raise ValueError(f"{path.name}: missing required columns {required_missing}; columns={columns}")
        rows = 0
        for row in reader:
            rows += 1
            word = (row.get("word") or row.get("tanzil_diac_imlaay") or row.get("tanzil_imlaay") or "").strip()
            for col, value in (
                ("word", word), ("lex", row.get("lex") or ""),
                ("root", row.get("root") or ""), ("pos", row.get("pos") or "")
            ):
                if not str(value).strip():
                    missing[col] = missing.get(col, 0) + 1
            if word:
                unique_words.add(word)
            if row.get("lex"):
                unique_lemmas.add(row["lex"].strip())
            if row.get("root"):
                unique_roots.add(row["root"].strip())
            if row.get("pos"):
                unique_pos.add(row["pos"].strip())
            key = tuple((row.get(k) or "").strip() for k in ("surah_index", "verse_index", "word_index"))
            if key in unique_keys:
                duplicate_keys += 1
            unique_keys.add(key)
        return {
            "rows": rows, "columns": columns,
            "unique_surface_forms": len(unique_words),
            "unique_lemmas": len(unique_lemmas),
            "unique_roots": len(unique_roots),
            "unique_pos_tags": len(unique_pos),
            "duplicate_verse_word_keys": duplicate_keys,
            "missing_values": missing,
            "sha256": digest.hexdigest(),
            "bytes": path.stat().st_size,
        }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    reports, errors = {}, {}
    for name in SPLITS:
        path = a.data_dir / name
        if path.exists():
            try:
                reports[name] = inspect_csv(path)
            except Exception as exc:
                errors[name] = str(exc)
    manifest = {
        "dataset": "MAQAM Quranic Arabic Morphological Analysis and Disambiguation",
        "source": "https://github.com/CAMeL-Lab/MAQAM-Quranic-Corpus",
        "source_commit": "2e52c1354a901e998a311c94f43d14c99f467f6f",
        "data_license": "CC-BY-4.0",
        "code_license": "MIT",
        "citation": "https://aclanthology.org/2026.arabicnlp-main.11/",
        "reports": reports,
        "audit_errors": errors,
        "audit_status": "complete" if not errors else "partial_with_file_errors",
        "data_note": "Q_Train/Q_Tune omit the root column; root is joined by surah/verse/word position from MAQAM Dataset.csv.",
        "training_policy": "Use Q_Train for fitting, Q_Tune for validation, and MAQAM_Gold_data only if position-disjoint from both. Q_All is excluded."
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
