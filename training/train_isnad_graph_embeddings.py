#!/usr/bin/env python3
"""Learn directed narrator-transition embeddings from source-linked hadith routes.

This is graph representation learning, not narrator identity resolution, grading,
continuity verification, or illal adjudication. Train/test separation is by
meaning_group_id; repeated edges shared across groups are removed from test.
"""
import argparse,json,hashlib,random
from collections import Counter
from pathlib import Path
import torch
from torch import nn
from torch.utils.data import DataLoader,TensorDataset

def split_group(g):
    return int(hashlib.sha256(str(g).encode()).hexdigest()[:8],16)%10==0

class TransE(nn.Module):
    def __init__(self,n,dim):
        super().__init__()
        self.entity=nn.Embedding(n,dim)
        self.relation=nn.Parameter(torch.empty(dim))
        nn.init.uniform_(self.entity.weight,-6/dim**0.5,6/dim**0.5)
        nn.init.uniform_(self.relation,-0.1,0.1)
    def score(self,h,t):
        return torch.linalg.vector_norm(self.entity(h)+self.relation-self.entity(t),ord=1,dim=-1)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--dim",type=int,default=128)
    p.add_argument("--epochs",type=int,default=5)
    p.add_argument("--batch-size",type=int,default=4096)
    p.add_argument("--max-train-edges",type=int,default=500000)
    p.add_argument("--seed",type=int,default=20261129)
    a=p.parse_args()
    random.seed(a.seed);torch.manual_seed(a.seed);torch.set_num_threads(2)
    train_counts=Counter(); test_edges=set(); names={}
    route_count=0; ignored=0
    with a.input.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():continue
            row=json.loads(line); route_count+=1
            gid=row.get("selected_group_id")
            chain=sorted((x for x in row.get("narrators_source_order",[]) if x.get("rawi_id") is not None and int(x.get("pos",0))>0),key=lambda x:int(x["pos"]))
            ids=[int(x["rawi_id"]) for x in chain]
            for x in chain:
                names.setdefault(int(x["rawi_id"]),{"name":x.get("name"),"nickname":x.get("nickname"),"rank":x.get("rank"),"tabaka":x.get("tabaka")})
            if len(ids)<2:
                ignored+=1;continue
            edges={(ids[i],ids[i+1]) for i in range(len(ids)-1)}
            if split_group(gid):test_edges.update(edges)
            else:train_counts.update(edges)
    # Keep test-only edges whose two endpoints have train-visible embeddings,
    # and remove any directed edge also observed in train.
    test_edges={e for e in test_edges if e not in train_counts and e[0] in names and e[1] in names}
    train_edges=list(train_counts.items())
    if a.max_train_edges and len(train_edges)>a.max_train_edges:
        train_edges=sorted(train_edges,key=lambda x:(-x[1],x[0]))[:a.max_train_edges]
    nodes=sorted({n for (h,t),_ in train_edges for n in (h,t)})
    node_to_idx={n:i for i,n in enumerate(nodes)}
    train_pairs=[(node_to_idx[h],node_to_idx[t]) for (h,t),_ in train_edges if h in node_to_idx and t in node_to_idx]
    test_pairs=[(node_to_idx[h],node_to_idx[t]) for h,t in test_edges if h in node_to_idx and t in node_to_idx]
    if len(train_pairs)<100 or len(test_pairs)<10:
        raise SystemExit(f"Insufficient graph edges: train={len(train_pairs)} test={len(test_pairs)}")
    ds=TensorDataset(torch.tensor(train_pairs,dtype=torch.long))
    dl=DataLoader(ds,batch_size=a.batch_size,shuffle=True)
    model=TransE(len(nodes),a.dim)
    opt=torch.optim.AdamW(model.parameters(),lr=.01,weight_decay=1e-6)
    history=[]; margin=1.0
    for ep in range(1,a.epochs+1):
        model.train(); losses=[]
        for (pos,) in dl:
            h,t=pos[:,0],pos[:,1]
            neg=torch.randint(0,len(nodes),(len(pos),),dtype=torch.long)
            same=neg.eq(t)
            while same.any():
                neg[same]=torch.randint(0,len(nodes),(int(same.sum()),),dtype=torch.long)
                same=neg.eq(t)
            opt.zero_grad()
            dpos=model.score(h,t); dneg=model.score(h,neg)
            loss=torch.relu(margin+dpos-dneg).mean()
            loss.backward(); nn.utils.clip_grad_norm_(model.parameters(),1.0);opt.step()
            losses.append(float(loss.detach()))
        history.append({"epoch":ep,"mean_margin_loss":sum(losses)/max(1,len(losses))})
    # Sampled tail-ranking diagnostic: 100 random negatives per held-out positive.
    model.eval(); rng=random.Random(a.seed); ranks=[]
    with torch.no_grad():
        for h,t in test_pairs[:10000]:
            neg=[rng.randrange(len(nodes)) for _ in range(100)]
            neg=[x if x!=t else (x+1)%len(nodes) for x in neg]
            hi=torch.full((101,),h,dtype=torch.long)
            ti=torch.tensor([t]+neg,dtype=torch.long)
            scores=model.score(hi,ti)
            rank=1+int((scores[1:]<scores[0]).sum())
            ranks.append(rank)
    mrr=sum(1/r for r in ranks)/len(ranks)
    hits10=sum(r<=10 for r in ranks)/len(ranks)
    a.output.mkdir(parents=True,exist_ok=True)
    torch.save({"entity_embeddings":model.entity.weight.detach().cpu(),
      "relation_followed_by":model.relation.detach().cpu(),"node_ids":nodes,
      "dimension":a.dim,"model":"TransE-directed-narrator-transition"},
      a.output/"narrator_transition_embeddings.pt")
    (a.output/"narrator_index.json").write_text(json.dumps({str(n):names.get(n,{}) for n in nodes},ensure_ascii=False),encoding="utf-8")
    manifest={"model":"Ajnas Narrator Transition Embeddings v0.1","architecture":"TransE directed single-relation graph embeddings",
      "task":"represent source-observed adjacent narrator transitions in hadith chains",
      "parameters":len(nodes)*a.dim+a.dim,"embedding_dimension":a.dim,"narrator_nodes":len(nodes),
      "source_routes_scanned":route_count,"routes_without_two_narrators":ignored,
      "unique_train_edges":len(train_pairs),"heldout_test_edges":len(test_pairs),
      "test_split":"stable 10% held out by meaning_group_id; train/test shared edges removed",
      "sampled_tail_ranking":{"negatives_per_positive":100,"evaluated_edges":len(ranks),"MRR":mrr,"Hits@10":hits10},
      "training_device":"CPU","epochs":a.epochs,"history":history,
      "source":"Hadith Knowledge Graph; https://github.com/qataruts/hadith",
      "warning":"Embedding proximity and link prediction reflect source graph patterns only; they do not establish narrator identity, reliability, meeting, continuity, authenticity, or an illal verdict."}
    (a.output/"training_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
