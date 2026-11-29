#!/usr/bin/env python3
"""Train a compact CPU-capable BiLSTM tagger for source-linked narrator mention spans.

Labels are inherited from exact offsets in Hadith Knowledge Graph. They are weak
source annotations, not expert judgments and not an illal classifier.
"""
import argparse, json, re, random, hashlib
from collections import Counter
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader

PAD, UNK = "<PAD>", "<UNK>"
LABELS = {"O": 0, "B-NARRATOR": 1, "I-NARRATOR": 2}

def tokenize(text):
    return [(m.group(), m.start(), m.end()) for m in re.finditer(r"\S+", text)]

def row_to_example(row):
    text = row.get("input_text", "")
    tokens = tokenize(text)
    labels = [0] * len(tokens)
    spans = row.get("target", {}).get("narrator_mentions", [])
    for span in spans:
        start, end = span.get("start"), span.get("end")
        if not isinstance(start, int) or not isinstance(end, int) or start < 0 or end <= start or end > len(text):
            raise ValueError(f"invalid span in {row.get('example_id')}: {span}")
        hit = [i for i, (_, a, b) in enumerate(tokens) if a < end and b > start]
        if not hit:
            raise ValueError(f"span has no token in {row.get('example_id')}: {span}")
        labels[hit[0]] = 1
        for i in hit[1:]:
            labels[i] = 2
    if not tokens:
        return None
    return {"tokens": [x[0] for x in tokens], "labels": labels,
            "case_id": row["case_id"], "split": row["split"]}

class TagDataset(Dataset):
    def __init__(self, examples, vocab, max_len):
        self.items=[]
        for x in examples:
            ids=[vocab.get(t,1) for t in x["tokens"][:max_len]]
            labs=x["labels"][:max_len]
            if ids:
                self.items.append((ids,labs))
    def __len__(self): return len(self.items)
    def __getitem__(self,i): return self.items[i]

def collate(batch):
    n=max(len(x[0]) for x in batch)
    ids=torch.zeros((len(batch),n),dtype=torch.long)
    labels=torch.full((len(batch),n),-100,dtype=torch.long)
    mask=torch.zeros((len(batch),n),dtype=torch.bool)
    for i,(xs,ys) in enumerate(batch):
        ids[i,:len(xs)]=torch.tensor(xs)
        labels[i,:len(ys)]=torch.tensor(ys)
        mask[i,:len(xs)]=True
    return ids,labels,mask

class BiLSTMTagger(nn.Module):
    def __init__(self,vocab_size,emb=128,hidden=128):
        super().__init__()
        self.embedding=nn.Embedding(vocab_size,emb,padding_idx=0)
        self.encoder=nn.LSTM(emb,hidden//2,batch_first=True,bidirectional=True)
        self.dropout=nn.Dropout(0.15)
        self.classifier=nn.Linear(hidden,3)
    def forward(self,x):
        h,_=self.encoder(self.embedding(x))
        return self.classifier(self.dropout(h))

def score(model, loader, device):
    model.eval(); tp=fp=fn=correct=total=0
    with torch.no_grad():
        for x,y,mask in loader:
            x,y,mask=x.to(device),y.to(device),mask.to(device)
            pred=model(x).argmax(-1)
            gold=y[mask]; guess=pred[mask]
            positive=gold.ne(0); predicted=guess.ne(0)
            tp += int((positive & predicted).sum())
            fp += int((~positive & predicted).sum())
            fn += int((positive & ~predicted).sum())
            correct += int((gold==guess).sum()); total += int(gold.numel())
    precision=tp/(tp+fp) if tp+fp else 0.0
    recall=tp/(tp+fn) if tp+fn else 0.0
    f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
    return {"token_accuracy":correct/total if total else 0.0,
            "entity_token_precision":precision,"entity_token_recall":recall,
            "entity_token_f1":f1,"gold_entity_tokens":tp+fn}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--max-examples",type=int,default=30000)
    p.add_argument("--max-length",type=int,default=256)
    p.add_argument("--epochs",type=int,default=3)
    p.add_argument("--batch-size",type=int,default=64)
    p.add_argument("--seed",type=int,default=20261129)
    a=p.parse_args()
    random.seed(a.seed); torch.manual_seed(a.seed); torch.set_num_threads(2)
    train=[]; test=[]; skipped=0
    with a.input.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip(): continue
            row=json.loads(line)
            if row.get("supervision_status")!="source_linked_weak_supervision":
                skipped+=1; continue
            ex=row_to_example(row)
            if ex is None: skipped+=1; continue
            (train if ex["split"]=="train" else test if ex["split"] in ("test","holdout") else []).append(ex) if ex["split"] in ("train","test","holdout") else None
    if not train or not test:
        raise SystemExit(f"Need non-empty train and test splits; got train={len(train)} test={len(test)}")
    random.shuffle(train); random.shuffle(test)
    train=train[:a.max_examples]
    test=test[:max(1000,a.max_examples//10)]
    counts=Counter(t for ex in train for t in ex["tokens"])
    vocab={PAD:0,UNK:1}
    for token,_ in counts.most_common(50000-len(vocab)):
        vocab[token]=len(vocab)
    train_ds=TagDataset(train,vocab,a.max_length)
    test_ds=TagDataset(test,vocab,a.max_length)
    train_dl=DataLoader(train_ds,batch_size=a.batch_size,shuffle=True,collate_fn=collate)
    test_dl=DataLoader(test_ds,batch_size=a.batch_size,shuffle=False,collate_fn=collate)
    device=torch.device("cpu")
    model=BiLSTMTagger(len(vocab)).to(device)
    optimizer=torch.optim.AdamW(model.parameters(),lr=2e-3,weight_decay=0.01)
    criterion=nn.CrossEntropyLoss(ignore_index=-100)
    history=[]
    for epoch in range(1,a.epochs+1):
        model.train(); total_loss=0.0; steps=0
        for x,y,_ in train_dl:
            x,y=x.to(device),y.to(device)
            optimizer.zero_grad()
            loss=criterion(model(x).reshape(-1,3),y.reshape(-1))
            loss.backward(); nn.utils.clip_grad_norm_(model.parameters(),1.0)
            optimizer.step(); total_loss+=float(loss); steps+=1
        metrics=score(model,test_dl,device)
        history.append({"epoch":epoch,"train_loss":total_loss/max(steps,1),"test":metrics})
    a.output.mkdir(parents=True,exist_ok=True)
    weights=a.output/"isnad_tagger.pt"
    torch.save({"state_dict":model.state_dict(),"vocab":vocab,
                "labels":LABELS,"architecture":{"embedding":128,"hidden":128,"encoder":"BiLSTM"}},
               weights)
    (a.output/"vocab.json").write_text(json.dumps(vocab,ensure_ascii=False),encoding="utf-8")
    manifest={
      "model":"Ajnas Isnad Mention Tagger v0.1","task":"token-level narrator mention span extraction",
      "architecture":"Embedding(128) + BiLSTM(128) + linear BIO classifier",
      "parameter_count":sum(x.numel() for x in model.parameters()),
      "weights_file":weights.name,"training_framework":f"PyTorch {torch.__version__}",
      "training_device":"CPU","training_examples":len(train_ds),"test_examples":len(test_ds),
      "source_examples_skipped":skipped,"vocabulary_size":len(vocab),"max_length":a.max_length,
      "epochs":a.epochs,"history":history,
      "supervision":"weak source-linked offsets from Hadith Knowledge Graph; not expert-adjudicated",
      "scope_warning":"These weights extract narrator mention spans only. They do not identify hadith causes, grade narrators, judge continuity, or adjudicate illal.",
      "source":"https://github.com/qataruts/hadith ; https://huggingface.co/datasets/emadjumaah/hadith-kg",
      "seed":a.seed
    }
    (a.output/"training_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"weights":str(weights),"parameters":manifest["parameter_count"],
      "train_examples":len(train_ds),"test_examples":len(test_ds),"history":history},ensure_ascii=False,indent=2))

if __name__=="__main__": main()
