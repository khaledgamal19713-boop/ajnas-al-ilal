#!/usr/bin/env python3
"""Build leak-checked MAQAM word-morphology examples from official splits."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

FEATURES = [
    "lex", "root", "pos", "prc3", "prc2", "prc1", "prc0", "per",
    "asp", "vox", "mod", "form_gen", "gen", "form_num", "num",
    "stt", "cas", "enc0", "enc1",
]
KEYS = ("surah_index", "verse_index", "word_index")


def load_rows(path, script):
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = set(reader.fieldnames or [])
        required = set(KEYS) | {"word"} | set(FEATURES)
        missing = sorted(required - cols)
        if missing:
            raise ValueError(f"{path.name} missing columns: {missing}; available={sorted(cols)}")
        for row in reader:
            word = (row.get("word") or "").strip()
            if not word:
                continue
            key = tuple((row.get(k) or "").strip() for k in KEYS)
            if not all(key):
                raise ValueError(f"{path.name}: row with missing verse-word key: {key}")
            target = {f: ((row.get(f) or "").strip() or "<MISSING>") for f in FEATURES}
            rows.append({
                "example_id": hashlib.sha256((script + "|" + "|".join(key)).encode()).hexdigest()[:20],
                "case_id": ":".join(key),
                "word": word,
                "script": script,
                "targets": target,
                "source": path.name,
                "source_key": list(key),
            })
    return rows


def load_pair(data_dir, prefix):
    out = []
    for script in ("imlaay", "uthmani"):
        path = data_dir / f"{prefix}_{script}.csv"
        if path.exists():
            out.extend(load_rows(path, script))
    return out


def unique_key_set(rows):
    return {tuple(x["source_key"]) for x in rows}


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    a = p.parse_args()
    train = load_pair(a.data_dir, "Q_Train")
    validation = load_pair(a.data_dir, "Q_Tune")
    test_path = a.data_dir / "MAQAM_Gold_data.csv"
    test = load_rows(test_path, "gold") if test_path.exists() else []

    train_keys = unique_key_set(train)
    val_keys = unique_key_set(validation)
    test_keys = unique_key_set(test)
    train_val_overlap = train_keys & val_keys
    train_test_overlap = train_keys & test_keys
    val_test_overlap = val_keys & test_keys
    if train_val_overlap:
        raise SystemExit(f"Train/validation leakage: {len(train_val_overlap)} verse-word keys overlap")
    if train_test_overlap or val_test_overlap:
        # Preserve the gold file in source artifacts, but never call it a held-out test.
        test = []
        test_status = (
            f"Gold split withheld: overlap with train={len(train_test_overlap)}, "
            f"validation={len(val_test_overlap)}"
        )
    else:
        test_status = "Gold split is position-disjoint from train and validation"

    a.output_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(a.output_dir / "train.jsonl", train)
    write_jsonl(a.output_dir / "validation.jsonl", validation)
    if test:
        write_jsonl(a.output_dir / "test.jsonl", test)
    report = {
        "dataset": "MAQAM Quranic Arabic Morphological Analysis and Disambiguation",
        "source": "https://github.com/CAMeL-Lab/MAQAM-Quranic-Corpus",
        "license": "CC-BY-4.0",
        "feature_targets": FEATURES,
        "train_examples": len(train),
        "validation_examples": len(validation),
        "test_examples": len(test),
        "train_unique_verse_word_positions": len(train_keys),
        "validation_unique_verse_word_positions": len(val_keys),
        "test_unique_verse_word_positions": len(test_keys) if test else 0,
        "train_validation_overlap": len(train_val_overlap),
        "train_test_overlap": len(train_test_overlap),
        "validation_test_overlap": len(val_test_overlap),
        "test_status": test_status,
        "script_augmentation": "Both Imlaay and Uthmani source forms are retained; coordinates remain grouped across splits.",
        "q_all_policy": "Q_All is deliberately excluded from fitting and evaluation because it is an aggregate split.",
        "warning": "Quranic Arabic morphology model; not a general classical Arabic or hadith-domain analyzer."
    }
    (a.output_dir / "dataset_manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
