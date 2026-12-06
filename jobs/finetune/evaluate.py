"""Compare base / fine-tuned / hosted on the test examples (hand-checked ones if any). Writes results/comparison.md.

  python evaluate.py --backends base,finetuned,hosted
Backends run only if available; others are printed as 'NOT RUN: <why>'. Nothing is faked.
  finetuned: env MODEL_PATH (GGUF of the fine-tuned model) + llama-cpp-python
  base:      env BASE_MODEL_PATH (GGUF of the un-tuned base model) + llama-cpp-python
  hosted:    idea_common.llm (LLM_BACKEND=anthropic + ANTHROPIC_API_KEY). With LLM_BACKEND=stub it is the rubric
             heuristic (not a model) and is labelled STUB.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from common import HERE, parse_user, read_jsonl, scorer_heuristic
from idea_common import llm
from metrics import summarize


class NotAvailable(Exception):
    pass


def llama_backend(env: str):
    path = os.getenv(env, "")
    if not path or not os.path.exists(path):
        raise NotAvailable(f"env {env} unset or file missing")
    try:
        from llama_cpp import Llama
    except ImportError as e:
        raise NotAvailable("llama-cpp-python not installed") from e
    m = Llama(model_path=path, n_ctx=4096, verbose=False)
    return (lambda msgs: m.create_chat_completion(messages=msgs, max_tokens=200, temperature=0)["choices"][0]["message"]["content"]), 0.0


def hosted_backend():
    stub = llm.backend() == "stub"
    H = scorer_heuristic()

    def run(msgs):
        idea, ev, feats = parse_user(msgs[1]["content"])
        for e in ev:
            e.setdefault("kind", "product")
        dim = msgs[0]["content"].split("Score the idea on ")[1].split(" using")[0]
        return llm.complete(msgs[0]["content"], msgs[1]["content"], agent="finetune.eval", stub=H.heuristic(dim, ev, feats))
    return run, (0.0 if stub else 0.0004), ("STUB: deterministic rubric heuristic, not a real model" if stub else "")


def get_backend(name: str):
    if name == "finetuned":
        fn, cost = llama_backend("MODEL_PATH"); return fn, cost, ""
    if name == "base":
        fn, cost = llama_backend("BASE_MODEL_PATH"); return fn, cost, ""
    if name == "hosted":
        return hosted_backend()
    raise NotAvailable(f"unknown backend {name}")


def load_examples(data: Path, allow_unchecked: bool) -> tuple[list[dict], bool]:
    meta = {m["id"]: m for m in read_jsonl(data / "meta.jsonl")}
    test = [r for r in read_jsonl(data / "test.jsonl")]
    checked = [r for r in test if meta[r["id"]]["human_checked"]]
    use, is_checked = (checked, True) if checked else (test if allow_unchecked else [], False)
    return [{"id": r["id"], "messages": r["messages"][:2], "gold": json.loads(r["messages"][2]["content"])["score"],
             "allowed": {e["evidence_id"] for e in parse_user(r["messages"][1]["content"])[1]}, "dimension": meta[r["id"]]["dimension"]}
            for r in use], is_checked


def fmt(v, pct=False):
    return "n/a" if v is None else (f"{v:.0%}" if pct else f"{v:.3f}")


def render(results: dict, n: int, checked: bool) -> str:
    L = ["# Scorer comparison: base vs fine-tuned vs hosted", ""]
    L.append(f"Examples: {n} test rows, labels = " + ("HUMAN-CHECKED" if checked else
             "**UNCHECKED DRAFT labels (heuristic/hosted draft). Indicative only; do the human check first (README step 4).**"))
    L += ["", "| backend | status | MAE | within 1 pt | valid JSON | real evidence ids | latency s/score | cost $/score |", "|---|---|---|---|---|---|---|---|"]
    for name, r in results.items():
        if "not_run" in r:
            L.append(f"| {name} | NOT RUN: {r['not_run']} | - | - | - | - | - | - |")
        else:
            s = r["summary"]
            L.append(f"| {name} | run{(' (' + r['note'] + ')') if r['note'] else ''} | {fmt(s['mae'])} | {fmt(s['within_1'], True)} | {fmt(s['valid_json'], True)} | "
                     f"{fmt(s['real_evidence_ids'], True)} | {fmt(s['latency_s'])} | {s['cost_per_score_usd']:.5f} |")
    L += ["", "MAE / within-1 are computed over valid outputs only (n_valid shown in results/comparison.json). Local-model cost is 0 API $ (CPU time not priced).",
          "", "## One case where fine-tuning did not help", "",
          "_TO FILL IN BY THE TEAM after a real run: example id, dimension, gold vs base vs fine-tuned score, and why (e.g. fine-tuned copies anchor wording, over-confident, hallucinated id)._", "",
          "- example id: ", "- idea / evidence summary: ", "- gold / base / fine-tuned / hosted: ", "- why fine-tuning did not help: ", "- what we would change: "]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--backends", default="base,finetuned,hosted")
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--out", default=str(HERE / "results"))
    ap.add_argument("--allow-unchecked", action="store_true", help="evaluate on draft labels when nothing is human-checked yet")
    a = ap.parse_args(argv)
    ex, checked = load_examples(Path(a.data), a.allow_unchecked)
    results = {}
    for name in a.backends.split(","):
        if not ex:
            results[name] = {"not_run": "no hand-checked examples (run apply_checked.py, or pass --allow-unchecked)"}
            continue
        try:
            fn, cost, note = (lambda t: (t + ("",) if len(t) == 2 else t))(get_backend(name))
        except NotAvailable as e:
            results[name] = {"not_run": str(e)}
            continue
        raw, lat = [], []
        for e in ex:
            t0 = time.time()
            try:
                raw.append(fn(e["messages"]))
            except Exception as err:  # noqa: BLE001
                raw.append(f"ERROR {err}")
            lat.append(time.time() - t0)
        results[name] = {"summary": summarize(raw, [e["gold"] for e in ex], [e["allowed"] for e in ex], lat, cost), "note": note}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    md = render(results, len(ex), checked)
    (out / "comparison.md").write_text(md)
    (out / "comparison.json").write_text(json.dumps(results, indent=1))
    print(md)


if __name__ == "__main__":
    main()
