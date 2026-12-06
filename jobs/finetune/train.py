"""LoRA / QLoRA supervised fine-tuning of the scorer on data/train.jsonl (+ val.jsonl). Needs a GPU.

  python train.py --config config.yaml
Loss covers the full chat text (prompt + answer). ponytail: assistant-only loss needs a chat template with generation
markers (Qwen lacks them); move to completion-only if the model starts imitating prompts.
Heavy imports are inside main() so `python train.py --help` works without torch.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import yaml


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.yaml")))
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text())
    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    if not torch.cuda.is_available():
        raise SystemExit("No GPU found. Use train_colab.ipynb (free T4) or a CUDA machine.")
    d = Path(cfg["data_dir"])
    ds = load_dataset("json", data_files={"train": str(d / "train.jsonl"), "validation": str(d / "val.jsonl")})
    ds = ds.select_columns(["messages"])
    tok = AutoTokenizer.from_pretrained(cfg["base_model"])
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16) if cfg["load_in_4bit"] else None
    model = AutoModelForCausalLM.from_pretrained(cfg["base_model"], quantization_config=q, torch_dtype=torch.float16, device_map="auto")
    lc, t = cfg["lora"], cfg["train"]
    peft_cfg = LoraConfig(r=lc["r"], lora_alpha=lc["alpha"], lora_dropout=lc["dropout"], target_modules=lc["target_modules"],
                          task_type="CAUSAL_LM")
    args = SFTConfig(output_dir=cfg["output_dir"], learning_rate=float(t["learning_rate"]), num_train_epochs=t["num_train_epochs"],
                     per_device_train_batch_size=t["per_device_train_batch_size"], gradient_accumulation_steps=t["gradient_accumulation_steps"],
                     max_seq_length=t["max_seq_length"], warmup_ratio=t["warmup_ratio"], lr_scheduler_type=t["lr_scheduler_type"],
                     logging_steps=t["logging_steps"], seed=t["seed"], fp16=t["fp16"], eval_strategy="epoch", save_strategy="epoch",
                     report_to="none")
    trainer = SFTTrainer(model=model, args=args, train_dataset=ds["train"], eval_dataset=ds["validation"], peft_config=peft_cfg,
                         processing_class=tok)
    trainer.train()
    trainer.save_model(cfg["output_dir"])
    tok.save_pretrained(cfg["output_dir"])
    print("adapter saved to", cfg["output_dir"])


if __name__ == "__main__":
    main()
