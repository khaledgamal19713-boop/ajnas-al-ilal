#!/usr/bin/env python3
"""Train a compact Arabic critic-discourse marker-family classifier.

This learns to recognize discovery-marker families from weak regex labels. It is
not a critic identity, hadith verdict, or illal-reasoning model.
"""
import argparse,json,random,hashlib
from collections import Counter
from pathlib import Path
import torch
from torch import nn
from torch.utils.data import Dataset,DataLoader

def tok(s): return s.split()
class DS(Dataset):
 def __init__(self,rows,vocab,label_map,max_len):
  self.data=[]
  for r in rows:
   ids=[vocab.get(t,1) for t in tok(r["input_text"])[:max_len]]
   if ids:self.data.append((ids,label_map[r["label"]]))
 def __len__(self):return len(self.data)
 def __getitem__(self,i):return self.data[i]
def collate(batch):
 n=max(len(x[0]) for x in batch); x=torch.zeros(len(batch),n,dtype=torch.long); y=torch.tensor([z[1] for z in batch])
 for i,(ids,_) in enumerate(batch):x[i,:len(ids)]=torch.tensor(ids)
 return x,y
class Classifier(nn.Module):
 def __init__(self,nv,nc):
  super().__init__(); self.emb=nn.Embedding(nv,128,padding_idx=0)
  self.enc=nn.GRU(128,96,batch_first=True,bidirectional=True)
  self.drop=nn.Dropout(.2); self.fc=nn.Sequential(nn.Linear(192,128),nn.ReLU(),nn.Dropout(.2),nn.Linear(128,nc))
 def forward(self,x):
  mask=x.ne(0); h,_=self.enc(self.emb(x)); h=h.masked_fill(~mask.unsqueeze(-1),-1e4)
  pooled=h.max(1).values
  return self.fc(self.drop(pooled))
def metrics(model,loader,device,nc):
 model.eval(); cm=[[0]*nc for _ in range(nc)]
 with torch.no_grad():
  for x,y in loader:
   p=model(x.to(device)).argmax(-1).cpu()
   for a,b in zip(y.tolist(),p.tolist()):cm[a][b]+=1
 f=[]; supported=[]
 for i in range(nc):
  tp=cm[i][i]; fp=sum(cm[j][i] for j in range(nc) if j!=i); fn=sum(cm[i][j] for j in range(nc) if j!=i)
  pr=tp/(tp+fp) if tp+fp else 0; re=tp/(tp+fn) if tp+fn else 0
  score=2*pr*re/(pr+re) if pr+re else 0
  if sum(cm[i])>0: f.append(score); supported.append(i)
 total=sum(map(sum,cm)); acc=sum(cm[i][i] for i in range(nc))/total if total else 0
 return {"accuracy":acc,"macro_f1":sum(f)/len(f) if f else 0,
         "supported_test_class_indices":supported,"per_class_f1_all_labels":[
          (2*(cm[i][i]/max(1,sum(cm[j][i] for j in range(nc))))*(cm[i][i]/max(1,sum(cm[i])))/
           max(1e-12,(cm[i][i]/max(1,sum(cm[j][i] for j in range(nc))))+(cm[i][i]/max(1,sum(cm[i])))))
          if sum(cm[i]) else None for i in range(nc)],"confusion_matrix":cm}
def main():
 p=argparse.ArgumentParser();p.add_argument("--input",required=True,type=Path);p.add_argument("--output",required=True,type=Path)
 p.add_argument("--epochs",type=int,default=12);p.add_argument("--seed",type=int,default=20261129);a=p.parse_args()
 random.seed(a.seed);torch.manual_seed(a.seed);torch.set_num_threads(2)
 rows=[json.loads(x) for x in a.input.read_text(encoding="utf-8").splitlines() if x.strip()]
 labels=sorted({r["label"] for r in rows}); lm={v:i for i,v in enumerate(labels)}
 tr=[r for r in rows if r["split"]=="train"]; va=[r for r in rows if r["split"]=="validation"]; te=[r for r in rows if r["split"]=="test"]
 if not tr or not te:raise SystemExit("Empty train/test split")
 freq=Counter(t for r in tr for t in tok(r["input_text"])); vocab={"<PAD>":0,"<UNK>":1}
 for t,_ in freq.most_common(30000):vocab.setdefault(t,len(vocab))
 train=DS(tr,vocab,lm,256); valid=DS(va,vocab,lm,256); test=DS(te,vocab,lm,256)
 dl=lambda ds,sh:DataLoader(ds,batch_size=32,shuffle=sh,collate_fn=collate)
 device=torch.device("cpu"); model=Classifier(len(vocab),len(labels)).to(device)
 opt=torch.optim.AdamW(model.parameters(),lr=.001,weight_decay=.01)
 train_counts=Counter(r["label"] for r in tr)
 weights=torch.tensor([(sum(train_counts.values())/(len(labels)*max(1,train_counts.get(label,0))))**0.5 for label in labels],dtype=torch.float)
 loss_fn=nn.CrossEntropyLoss(weight=weights)
 best=-1; best_state=None; history=[]
 for ep in range(1,a.epochs+1):
  model.train(); ls=[]
  for x,y in dl(train,True):
   opt.zero_grad(); loss=loss_fn(model(x),y);loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1);opt.step();ls.append(float(loss.detach()))
  vm=metrics(model,dl(valid,False),device,len(labels)) if len(valid) else {"macro_f1":0}
  tm=metrics(model,dl(test,False),device,len(labels))
  history.append({"epoch":ep,"train_loss":sum(ls)/max(1,len(ls)),"validation_macro_f1":vm["macro_f1"],"test":tm})
  if vm["macro_f1"]>best:best=vm["macro_f1"];best_state={k:v.detach().cpu().clone() for k,v in model.state_dict().items()}
 if best_state:model.load_state_dict(best_state)
 final=metrics(model,dl(test,False),device,len(labels))
 a.output.mkdir(parents=True,exist_ok=True)
 torch.save({"state_dict":model.state_dict(),"vocab":vocab,"labels":labels,
  "architecture":"Embedding128 + BiGRU96x2 + max-pool + MLP","max_length":256},a.output/"critic_marker_classifier.pt")
 manifest={"model":"Ajnas Critic Marker Classifier v0.1","task":"classify source-discovery marker family in Arabic critic-text context",
  "labels":labels,"parameter_count":sum(p.numel() for p in model.parameters()),"vocabulary_size":len(vocab),
  "train_examples":len(train),"validation_examples":len(valid),"test_examples":len(test),
  "split_unit":"book-level","device":"CPU","epochs":a.epochs,"history":history,"final_test":final,"train_label_counts":dict(train_counts),
  "supervision":"weak regex marker-family labels only",
  "limitations":["Does not identify actual speaker or critic.","Does not determine whether a passage is a complete case.",
   "Does not infer hadith defects or issue judgments.","Book-level split reduces but does not eliminate lexical-template leakage."]}
 (a.output/"training_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
 (a.output/"vocab.json").write_text(json.dumps(vocab,ensure_ascii=False),encoding="utf-8")
 print(json.dumps({"parameters":manifest["parameter_count"],"train":len(train),"validation":len(valid),"test":len(test),"metrics":final},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
