#!/usr/bin/env python3
"""Train a compact character BiGRU multi-task morphological tagger on MAQAM."""
import argparse
import json
import random
from collections import Counter
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader

FEATURES = [
    "lex", "root", "pos", "prc3", "prc2", "prc1", "prc0", "per",
    "asp", "vox", "mod", "form_gen", "gen", "form_num", "num",
    "stt", "cas", "enc0", "enc1",
]
PAD = 0
UNK = 1


def read_jsonl(path):
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


class MorphDataset(Dataset):
    def __init__(self, rows, char_vocab, label_vocabs, max_chars):
        self.items = []
        for row in rows:
            chars = [char_vocab.get(ch, UNK) for ch in row["word"][:max_chars]]
            if not chars:
                chars = [UNK]
            labels = [label_vocabs[f].get(row["targets"][f], UNK) for f in FEATURES]
            self.items.append((chars, labels))

    def __len__(self):
        return len(self.items)

    def __getitem__(self, idx):
        return self.items[idx]


def collate(batch):
    max_len = max(len(x[0]) for x in batch)
    x = torch.full((len(batch), max_len), PAD, dtype=torch.long)
    y = torch.tensor([z[1] for z in batch], dtype=torch.long)
    mask = torch.zeros((len(batch), max_len), dtype=torch.bool)
    for i, (chars, _) in enumerate(batch):
        x[i, :len(chars)] = torch.tensor(chars)
        mask[i, :len(chars)] = True
    return x, y, mask


class MultiTaskCharBiGRU(nn.Module):
    def __init__(self, vocab_size, class_sizes, emb=64, hidden=128):
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, emb, padding_idx=PAD)
        self.encoder = nn.GRU(emb, hidden // 2, batch_first=True, bidirectional=True)
        self.dropout = nn.Dropout(0.2)
        self.heads = nn.ModuleDict({f: nn.Linear(hidden, class_sizes[f]) for f in FEATURES})

    def forward(self, x, mask):
        h = self.embedding(x)
        h, _ = self.encoder(h)
        maskf = mask.unsqueeze(-1).float()
        pooled = (h * maskf).sum(1) / maskf.sum(1).clamp_min(1.0)
        pooled = self.dropout(pooled)
        return {f: self.heads[f](pooled) for f in FEATURES}


def metrics(model, loader, device):
    model.eval()
    correct = Counter()
    total = Counter()
    exact = 0
    n = 0
    with torch.no_grad():
        for x, y, mask in loader:
            x, y, mask = x.to(device), y.to(device), mask.to(device)
            logits = model(x, mask)
            preds = torch.stack([logits[f].argmax(-1) for f in FEATURES], dim=1)
            matches = preds.eq(y)
            exact += int(matches.all(1).sum())
            n += len(y)
            for i, f in enumerate(FEATURES):
                correct[f] += int(matches[:, i].sum())
                total[f] += len(y)
    return {
        "feature_accuracy": {f: correct[f] / max(1, total[f]) for f in FEATURES},
        "macro_feature_accuracy": sum(correct[f] / max(1, total[f]) for f in FEATURES) / len(FEATURES),
        "all_19_features_exact_match": exact / max(1, n),
        "examples": n,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--epochs", type=int, default=8)
    p.add_argument("--batch-size", type=int, default=256)
    p.add_argument("--max-chars", type=int, default=48)
    p.add_argument("--seed", type=int, default=20261130)
    a = p.parse_args()
    random.seed(a.seed)
    torch.manual_seed(a.seed)
    torch.set_num_threads(2)

    train_rows = read_jsonl(a.data_dir / "train.jsonl")
    val_rows = read_jsonl(a.data_dir / "validation.jsonl")
    test_path = a.data_dir / "test.jsonl"
    test_rows = read_jsonl(test_path) if test_path.exists() else []
    if not train_rows or not val_rows:
        raise SystemExit("Train and validation sets must both be non-empty")

    char_counts = Counter(ch for row in train_rows for ch in row["word"][:a.max_chars])
    char_vocab = {"<PAD>": PAD, "<UNK>": UNK}
    for ch, _ in char_counts.most_common():
        if ch not in char_vocab:
            char_vocab[ch] = len(char_vocab)

    label_vocabs = {}
    for f in FEATURES:
        values = sorted({row["targets"][f] for row in train_rows})
        label_vocabs[f] = {"<UNK>": UNK}
        for value in values:
            if value not in label_vocabs[f]:
                label_vocabs[f][value] = len(label_vocabs[f])

    train_ds = MorphDataset(train_rows, char_vocab, label_vocabs, a.max_chars)
    val_ds = MorphDataset(val_rows, char_vocab, label_vocabs, a.max_chars)
    test_ds = MorphDataset(test_rows, char_vocab, label_vocabs, a.max_chars) if test_rows else None
    train_dl = DataLoader(train_ds, batch_size=a.batch_size, shuffle=True, collate_fn=collate)
    val_dl = DataLoader(val_ds, batch_size=a.batch_size, shuffle=False, collate_fn=collate)
    test_dl = DataLoader(test_ds, batch_size=a.batch_size, shuffle=False, collate_fn=collate) if test_ds else None
    class_sizes = {f: len(label_vocabs[f]) for f in FEATURES}
    model = MultiTaskCharBiGRU(len(char_vocab), class_sizes)
    device = torch.device("cpu")
    model.to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.002, weight_decay=0.0001)
    losses = {f: nn.CrossEntropyLoss() for f in FEATURES}
    history = []
    for epoch in range(1, a.epochs + 1):
        model.train()
        total_loss = 0.0
        batches = 0
        for x, y, mask in train_dl:
            x, y, mask = x.to(device), y.to(device), mask.to(device)
            optimizer.zero_grad()
            logits = model(x, mask)
            loss = sum(losses[f](logits[f], y[:, i]) for i, f in enumerate(FEATURES)) / len(FEATURES)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            total_loss += float(loss.detach())
            batches += 1
        val = metrics(model, val_dl, device)
        history.append({"epoch": epoch, "train_loss": total_loss / max(1, batches), "validation": val})
        print(json.dumps(history[-1], ensure_ascii=False))

    a.output_dir.mkdir(parents=True, exist_ok=True)
    weights_path = a.output_dir / "maqam_char_bigru.pt"
    torch.save({
        "state_dict": model.state_dict(),
        "char_vocab": char_vocab,
        "label_vocabs": label_vocabs,
        "features": FEATURES,
        "architecture": {"embedding": 64, "bigru_hidden": 128, "pooling": "masked_mean"},
    }, weights_path)
    final_metrics = metrics(model, val_dl, device)
    final_test_metrics = metrics(model, test_dl, device) if test_dl else None
    manifest = {
        "model": "Ajnas MAQAM Quranic Morphology v0.1",
        "architecture": "character embedding(64) + BiGRU(128) + 19 categorical feature heads",
        "parameters": sum(p.numel() for p in model.parameters()),
        "train_examples": len(train_ds),
        "validation_examples": len(val_ds),
        "char_vocab_size": len(char_vocab),
        "feature_class_counts": {f: len(label_vocabs[f]) for f in FEATURES},
        "epochs": a.epochs,
        "training_device": "CPU",
        "history": history,
        "final_validation": final_metrics,
        "independent_gold_test": final_test_metrics,
        "data_source": "CAMeL-Lab MAQAM Quranic Arabic Morphological Analysis and Disambiguation",
        "data_license": "CC-BY-4.0",
        "warning": "This model is trained on Quranic Arabic word-level morphology. It is not a general Arabic morphology model and does not perform syntactic parsing or hadith criticism."
    }
    (a.output_dir / "training_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
