"""Merge the LoRA adapter into the base model and export a Q4 GGUF for CPU serving (services/scorer, MODEL_PATH).

  python merge_and_export.py --adapter out/adapter --llama-cpp ~/llama.cpp --out out
Needs a llama.cpp checkout (convert_hf_to_gguf.py) and a built `llama-quantize`. Output: out/scorer-lora-v1.Q4_K_M.gguf
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.yaml")))
    ap.add_argument("--adapter", default="out/adapter")
    ap.add_argument("--out", default="out")
    ap.add_argument("--llama-cpp", required=True, help="path to a llama.cpp checkout with llama-quantize built (build/bin)")
    ap.add_argument("--name", default="scorer-lora-v1")
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text())
    import torch
    from peft import AutoPeftModelForCausalLM
    from transformers import AutoTokenizer

    out, merged = Path(a.out), Path(a.out) / "merged"
    model = AutoPeftModelForCausalLM.from_pretrained(a.adapter, torch_dtype=torch.float16).merge_and_unload()
    model.save_pretrained(merged)
    AutoTokenizer.from_pretrained(cfg["base_model"]).save_pretrained(merged)
    f16, q4 = out / f"{a.name}.f16.gguf", out / f"{a.name}.Q4_K_M.gguf"
    lc = Path(a.llama_cpp).expanduser()
    subprocess.run([sys.executable, str(lc / "convert_hf_to_gguf.py"), str(merged), "--outfile", str(f16), "--outtype", "f16"], check=True)
    quant = next((p for p in (lc / "build/bin/llama-quantize", lc / "llama-quantize") if p.exists()), None)
    if not quant:
        raise SystemExit("llama-quantize not found: build llama.cpp first (cmake -B build && cmake --build build -t llama-quantize)")
    subprocess.run([str(quant), str(f16), str(q4), "Q4_K_M"], check=True)
    print("GGUF:", q4)


if __name__ == "__main__":
    main()
