#!/usr/bin/env python3
"""Audit the pinned MAQAM Quranic Arabic morphology CSV release."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

REQUIRED = {"surah_index", "verse_index", "word_index", "word", "lex", "pos", "root"}
SPLITS = [
    "Q_Train_imlaay.csv", "Q_Tune_imlaay.csv",
    "Q_Train_uthmani.csv", "Q_Tune_uthmani.csv",
    "MAQAM_Gold_data.csv", "MAQAM Dataset.csv",
]


def inspect_csv(path):
    digest = hashlib.sha256()
    with path.open("rb") as raw:
        for chunk in iter(lambda: raw.read(1024 * 1024), b""):
            digest.update(chunk)
    counts = {}
    unique_words = set()
    unique_roots = set()
    unique_lemmas = set()
    unique_pos = set()
    unique_keys = set()
    duplicate_keys = 0
    missing = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        required_missing = sorted(REQUIRED - set(columns))
        if required_missing:
            raise ValueError(f"{path.name}: missing required columns {required_missing}; columns={columns}")
        rows = 0
        for row in reader:
            rows += 1
            for col in ("word", "lex", "root", "pos"):
                value = (row.get(col) or "").strip()
                if not value:
                    missing[col] = missing.get(col, 0) + 1
            unique_words.add((row.get("word") or "").strip())
            unique_roots.add((row.get("root") or "").strip())
            unique_lemmas.add((row.get("lex") or "").strip())
            unique_pos.add((row.get("pos") or "").strip())
            key = tuple((row.get(k) or "").strip() for k in
                        ("surah_index", "verse_index", "word_index"))
            if key in unique_keys:
                duplicate_keys += 1
            unique_keys.add(key)
        counts = {
            "rows": rows,
            "columns": columns,
            "unique_surface_forms": len(unique_words),
            "unique_lemmas": len(unique_lemmas),
            "unique_roots": len(unique_roots),
            "unique_pos_tags": len(unique_pos),
            "duplicate_verse_word_keys": duplicate_keys,
            "missing_values": missing,
            "sha256": digest.hexdigest(),
            "bytes": path.stat().st_size,
        }
    return counts


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    reports = {}
    errors = {}
    for name in SPLITS:
        path = a.data_dir / name
        if path.exists():
            try:
                reports[name] = inspect_csv(path)
            except Exception as exc:
                errors[name] = str(exc)
    for script in ("imlaay", "uthmani"):
        train = reports.get(f"Q_Train_{script}.csv")
        tune = reports.get(f"Q_Tune_{script}.csv")
        if train and tune:
            reports[f"split_check_{script}"] = {
                "train_rows": train["rows"],
                "tune_rows": tune["rows"],
                "separate_files": True,
                "note": "Verse-word overlap is checked in the training-data builder before model fitting."
            }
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
        "training_policy": (
            "Use Q_Train for fitting and Q_Tune for validation only after the "
            "word-position split audit; do not use Q_All as a held-out test set."
        )
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
