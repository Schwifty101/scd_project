# M10t: scorer fine-tuning pipeline

Goal: a small open model (default Qwen2.5-1.5B-Instruct) fine-tuned with LoRA/QLoRA to output the scorer JSON
`{score, confidence, evidence_ids, reason}`, served on CPU as a GGUF by `services/scorer` (`MODEL_PATH`).

**Status: scripts and tests only. No model has been trained and no result is claimed here.** Two steps are manual:
the GPU training run (step 5) and the human label check (step 4).

Run from `jobs/finetune/` with the repo venv (`../../.venv/bin/python`). Dataset/eval need only the repo venv;
training needs `requirements-train.txt` on a GPU (Colab T4).

## Commands, in order

1. **Unit tests** (metrics, dataset, split-by-idea, apply_checked, evaluate): `../../.venv/bin/python -m pytest -q`
2. **Dry run on a synthetic corpus** (never train on this; `meta.jsonl` marks `corpus: synthetic`):
   `../../.venv/bin/python build_dataset.py --synthetic --out /tmp/ds_dry`
3. **Build the real dataset** (needs `data/cards_snapshot.jsonl`, one Card per line):
   `LLM_BACKEND=stub ../../.venv/bin/python build_dataset.py --cards ../../data/cards_snapshot.jsonl --target 420`
   - With `ANTHROPIC_API_KEY` (and `LLM_BACKEND` unset/`anthropic`) the draft labels come from the hosted model + rubric
     (`label_source: hosted:<model>`; falls back per example to the heuristic). With `LLM_BACKEND=stub` they come from the
     deterministic rubric heuristic and every row says `label_source: heuristic`.
   - Writes `data/{all,train,val,test}.jsonl` (chat format: `messages` system/user/assistant, same prompt as the scorer
     service), `data/meta.jsonl` (id, idea_id, dimension, level, label_source, human_checked, split, corpus),
     `data/to_check.csv`, `data/stats.json`.
   - Covers all six dimensions and score levels 0-5 (balanced per dimension x level; `stats.json` lists levels reached).
   - Split is **by idea** (about 20% of ideas to test, at least 60 test rows; about 10% of the rest to val). Ideas whose id or text
     appears in `eval/labelled_ideas.jsonl` are excluded (if that file exists).
   - Ideas are built from product cards; evidence sets are related cards of controlled richness (0-24 complaints, 0-19 products,
     offset into the similarity ranking, synthetic niche growth), plus random profiles and scope/risk suffixes to spread the features.
   - Heuristic labels teach the model the rubric function but are not ground truth; the test set must be human-checked.
4. **HUMAN CHECK (manual, required before trusting any metric).** Open `data/to_check.csv` (80 test rows, stratified by
   dimension and level). For each row a team member reads idea + evidence + rubric, writes `human_score` (0-5) and their name in
   `checked_by`. Do not copy the draft. Then merge:
   `../../.venv/bin/python apply_checked.py --csv data/to_check.csv --data data`
   Only rows with a numeric score in [0,5] and a non-empty `checked_by` are merged (`human_checked=true`); others are reported
   as rejected or stay unchecked. Nobody has done this yet; no human labels exist in the repo.
5. **Train** on a T4: open `train_colab.ipynb` in Colab (clones the repo, installs, trains, merges, exports GGUF Q4_K_M, uploads a
   release asset). Or on any CUDA box: `pip install -r requirements-train.txt && python train.py --config config.yaml`, then
   `python merge_and_export.py --adapter out/adapter --llama-cpp ~/llama.cpp --out out`.
   Settings are in `config.yaml`: base `Qwen/Qwen2.5-1.5B-Instruct`, 4-bit QLoRA, LoRA r=16 alpha=32 dropout=0.05 on all linear
   layers, lr 2e-4 cosine, 3 epochs, batch 2 x grad-accum 8 (effective 16), max length 3072, fp16, seed 7.
   **Record the actually used settings and the final train/val loss here after the run:** _not run yet_.
6. **Serve**: put the GGUF where the scorer can read it and set `MODEL_PATH=/models/scorer-lora-v1.Q4_K_M.gguf`
   (+ `pip install llama-cpp-python` in the scorer image). Without it the scorer falls back to the hosted model, logged at
   `GET /fallbacks`.
7. **Evaluate** (base vs fine-tuned vs hosted; unavailable ones are printed as NOT RUN):
   `MODEL_PATH=... BASE_MODEL_PATH=<base GGUF> ../../.venv/bin/python evaluate.py --backends base,finetuned,hosted`
   Writes `results/comparison.md` + `comparison.json` with MAE, share within 1 point, valid-JSON rate, share of real evidence ids,
   latency, cost per score. It uses hand-checked rows only; before step 4 it refuses unless `--allow-unchecked` (then the report
   carries an UNCHECKED banner). With `LLM_BACKEND=stub` the hosted column is the rubric heuristic and is labelled STUB (it
   equals the draft labels, so its MAE is meaningless). Fill the "one case where fine-tuning did not help" section by hand.

## Files
`build_dataset.py` `apply_checked.py` `train.py` `merge_and_export.py` `evaluate.py` `metrics.py` `common.py` `synth.py`
`config.yaml` `requirements-train.txt` `train_colab.ipynb` `tests/`. Generated: `data/`, `results/`, `out/` (do not commit `out/`).
