#!/usr/bin/env python3
"""QLoRA supervised fine-tuning on human-verified hadith-criticism examples."""
import argparse, json, subprocess, sys
from pathlib import Path
import torch
from torch.utils.data import Dataset
from transformers import (AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig,
                          Trainer, TrainingArguments)
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

class JsonlChatDataset(Dataset):
    def __init__(self,path,tokenizer,max_length):
        self.rows=[]
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            row=json.loads(line)
            if row.get("split")!="train": continue
            messages=row["messages"]
            prompt=tokenizer.apply_chat_template(messages[:-1],tokenize=True,
                    add_generation_prompt=True)
            full=tokenizer.apply_chat_template(messages,tokenize=True,
                    add_generation_prompt=False)
            full=full[:max_length]
            prompt_len=min(len(prompt),len(full))
            if prompt_len >= len(full):
                continue
            labels=list(full)
            labels[:prompt_len]=[-100]*prompt_len
            self.rows.append({"input_ids":full,"attention_mask":[1]*len(full),"labels":labels})
        if not self.rows: raise ValueError("No train examples with target tokens found after truncation")
    def __len__(self): return len(self.rows)
    def __getitem__(self,i): return self.rows[i]

class PadCollator:
    def __init__(self,tokenizer): self.pad=tokenizer.pad_token_id
    def __call__(self,features):
        n=max(len(x["input_ids"]) for x in features)
        ids=[]; masks=[]; labels=[]
        for x in features:
            k=n-len(x["input_ids"])
            ids.append(x["input_ids"]+[self.pad]*k)
            masks.append(x["attention_mask"]+[0]*k)
            labels.append(x["labels"]+[-100]*k)
        return {"input_ids":torch.tensor(ids),"attention_mask":torch.tensor(masks),
                "labels":torch.tensor(labels)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--model",default="Qwen/Qwen3-8B")
    p.add_argument("--epochs",type=float,default=2)
    p.add_argument("--max-length",type=int,default=4096)
    p.add_argument("--batch-size",type=int,default=1)
    p.add_argument("--grad-accum",type=int,default=16)
    p.add_argument("--learning-rate",type=float,default=1e-4)
    p.add_argument("--no-4bit",action="store_true")
    a=p.parse_args()
    subprocess.run([sys.executable,str(Path(__file__).with_name("validate_training_data.py")), "--input",a.input],check=True)
    if not torch.cuda.is_available():
        raise SystemExit("CUDA GPU is required for this QLoRA training script.")
    tokenizer=AutoTokenizer.from_pretrained(a.model)
    if tokenizer.pad_token_id is None: tokenizer.pad_token=tokenizer.eos_token
    quant=None if a.no_4bit else BitsAndBytesConfig(
        load_in_4bit=True,bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16,
        bnb_4bit_use_double_quant=True)
    model=AutoModelForCausalLM.from_pretrained(
        a.model,device_map="auto",quantization_config=quant,torch_dtype="auto")
    if not a.no_4bit: model=prepare_model_for_kbit_training(model)
    model.gradient_checkpointing_enable()
    lora=LoraConfig(r=32,lora_alpha=64,lora_dropout=0.05,
        target_modules=["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"],
        bias="none",task_type="CAUSAL_LM")
    model=get_peft_model(model,lora)
    model.print_trainable_parameters()
    dataset=JsonlChatDataset(a.input,tokenizer,a.max_length)
    args=TrainingArguments(output_dir=a.output,num_train_epochs=a.epochs,
        per_device_train_batch_size=a.batch_size,
        gradient_accumulation_steps=a.grad_accum,
        learning_rate=a.learning_rate,warmup_ratio=0.03,
        lr_scheduler_type="cosine",logging_steps=10,
        save_strategy="epoch",save_total_limit=3,
        bf16=torch.cuda.is_bf16_supported(),
        fp16=not torch.cuda.is_bf16_supported(),
        gradient_checkpointing=True,
        optim="paged_adamw_8bit" if not a.no_4bit else "adamw_torch",
        report_to="none",remove_unused_columns=False)
    trainer=Trainer(model=model,args=args,train_dataset=dataset,
        data_collator=PadCollator(tokenizer))
    trainer.train()
    model.save_pretrained(a.output)
    tokenizer.save_pretrained(a.output)
    Path(a.output,"training_manifest.json").write_text(json.dumps({
        "base_model":a.model,"train_examples":len(dataset),
        "epochs":a.epochs,"max_length":a.max_length,
        "method":"QLoRA" if not a.no_4bit else "LoRA",
        "data_source":str(Path(a.input).resolve()),
        "warning":"Adapter is not a validated hadith critic; evaluate on a case-disjoint expert holdout."
    },ensure_ascii=False,indent=2),encoding="utf-8")
if __name__=="__main__": main()
