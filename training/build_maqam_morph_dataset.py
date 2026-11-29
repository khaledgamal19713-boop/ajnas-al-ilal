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


def key_of(row):
    return tuple((row.get(k) or "").strip() for k in KEYS)


def load_root_lookup(path):
    if not path.exists():
        raise FileNotFoundError("MAQAM Dataset.csv is required to supply roots for Q_Train/Q_Tune")
    lookup = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = set(KEYS) | {"root"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"MAQAM Dataset.csv missing columns: {sorted(missing)}")
        for row in reader:
            key = key_of(row)
            if all(key):
                lookup[key] = (row.get("root") or "").strip() or "<MISSING>"
    return lookup


def load_rows(path, script, root_lookup=None):
    rows = []
    missing_roots = 0
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = set(reader.fieldnames or [])
        required = set(KEYS) | {"word", "lex", "pos"} | (set(FEATURES) - {"root"})
        missing = sorted(required - cols)
        if missing:
            raise ValueError(f"{path.name} missing columns: {missing}; available={sorted(cols)}")
        for row in reader:
            word = (row.get("word") or "").strip()
            if not word:
                continue
            key = key_of(row)
            if not all(key):
                raise ValueError(f"{path.name}: row with missing verse-word key: {key}")
            root = (row.get("root") or "").strip()
            if not root and root_lookup is not None:
                root = root_lookup.get(key, "")
            if not root:
                root = "<MISSING>"
                missing_roots += 1
            target = {f: ((row.get(f) or "").strip() or "<MISSING>") for f in FEATURES if f != "root"}
            target["root"] = root
            rows.append({
                "example_id": hashlib.sha256((script + "|" + "|".join(key)).encode()).hexdigest()[:20],
                "case_id": ":".join(key),
                "word": word,
                "script": script,
                "targets": {f: target[f] for f in FEATURES},
                "source": path.name,
                "source_key": list(key),
            })
    return rows, missing_roots


def load_pair(data_dir, prefix, root_lookup):
    out, missing_roots = [], 0
    for script in ("imlaay", "uthmani"):
        path = data_dir / f"{prefix}_{script}.csv"
        if path.exists():
            rows, missing = load_rows(path, script, root_lookup)
            out.extend(rows)
            missing_roots += missing
    return out, missing_roots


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
    root_lookup = load_root_lookup(a.data_dir / "MAQAM Dataset.csv")
    train, train_missing_roots = load_pair(a.data_dir, "Q_Train", root_lookup)
    validation, val_missing_roots = load_pair(a.data_dir, "Q_Tune", root_lookup)
    test_path = a.data_dir / "MAQAM_Gold_data.csv"
    test, _ = load_rows(test_path, "gold") if test_path.exists() else ([], 0)

    train_keys, val_keys, test_keys = map(unique_key_set, (train, validation, test))
    train_val_overlap = train_keys & val_keys
    train_test_overlap = train_keys & test_keys
    val_test_overlap = val_keys & test_keys
    if train_val_overlap:
        raise SystemExit(f"Train/validation leakage: {len(train_val_overlap)} verse-word keys overlap")
    if train_test_overlap or val_test_overlap:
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
        "train_missing_root_after_join": train_missing_roots,
        "validation_missing_root_after_join": val_missing_roots,
        "test_status": test_status,
        "root_source": "Joined by surah_index, verse_index, word_index from MAQAM Dataset.csv",
        "script_augmentation": "Both Imlaay and Uthmani source forms are retained; verse-word positions remain grouped across splits.",
        "q_all_policy": "Q_All is deliberately excluded from fitting and evaluation because it is an aggregate split.",
        "warning": "Quranic Arabic morphology model; not a general classical Arabic or hadith-domain analyzer."
    }
    (a.output_dir / "dataset_manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
