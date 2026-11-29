#!/usr/bin/env python3
"""Run the Ajnas MAQAM character-BiGRU morphology model on Arabic words."""
import argparse
import json
import torch
from torch import nn

FEATURES = [
    "lex", "root", "pos", "prc3", "prc2", "prc1", "prc0", "per",
    "asp", "vox", "mod", "form_gen", "gen", "form_num", "num",
    "stt", "cas", "enc0", "enc1",
]
PAD, UNK = 0, 1


class MultiTaskCharBiGRU(nn.Module):
    def __init__(self, vocab_size, class_sizes, emb=64, hidden=128):
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, emb, padding_idx=PAD)
        self.encoder = nn.GRU(emb, hidden // 2, batch_first=True, bidirectional=True)
        self.dropout = nn.Dropout(0.2)
        self.heads = nn.ModuleDict({f: nn.Linear(hidden, class_sizes[f]) for f in FEATURES})

    def forward(self, x, mask):
        h, _ = self.encoder(self.embedding(x))
        maskf = mask.unsqueeze(-1).float()
        pooled = (h * maskf).sum(1) / maskf.sum(1).clamp_min(1.0)
        return {f: self.heads[f](self.dropout(pooled)) for f in FEATURES}


def load_predictor(path):
    checkpoint = torch.load(path, map_location="cpu")
    char_vocab = checkpoint["char_vocab"]
    label_vocabs = checkpoint["label_vocabs"]
    model = MultiTaskCharBiGRU(
        len(char_vocab), {f: len(label_vocabs[f]) for f in FEATURES}
    )
    model.load_state_dict(checkpoint["state_dict"])
    model.eval()
    inverse = {f: {idx: label for label, idx in label_vocabs[f].items()} for f in FEATURES}
    return model, char_vocab, inverse


def predict(words, model, char_vocab, inverse, max_chars=48):
    sequences = [[char_vocab.get(ch, UNK) for ch in word[:max_chars]] or [UNK] for word in words]
    width = max(map(len, sequences))
    x = torch.full((len(words), width), PAD, dtype=torch.long)
    mask = torch.zeros((len(words), width), dtype=torch.bool)
    for i, seq in enumerate(sequences):
        x[i, :len(seq)] = torch.tensor(seq)
        mask[i, :len(seq)] = True
    with torch.no_grad():
        logits = model(x, mask)
        output = []
        for i, word in enumerate(words):
            row = {"word": word}
            for feature in FEATURES:
                idx = int(logits[feature][i].argmax())
                value = inverse[feature].get(idx, "<UNSEEN_LABEL>")
                row[feature] = value if value != "<UNK>" else "<UNSEEN_LABEL>"
            output.append(row)
    return output


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--weights", required=True)
    p.add_argument("--word", action="append", required=True, help="Arabic word; repeat for multiple words")
    a = p.parse_args()
    model, char_vocab, inverse = load_predictor(a.weights)
    print(json.dumps(predict(a.word, model, char_vocab, inverse), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
