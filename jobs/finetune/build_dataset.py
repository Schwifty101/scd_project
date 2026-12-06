"""Build the scorer fine-tuning dataset from data/cards_snapshot.jsonl (or --synthetic for a dry run).

  python build_dataset.py --cards ../../data/cards_snapshot.jsonl --target 420
Labels: hosted model + rubric when LLM_BACKEND != stub, else the deterministic rubric heuristic (label_source=heuristic).
These are DRAFT labels. Only apply_checked.py (after a human fills to_check.csv) sets human_checked=true.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

from common import (DIMS, HERE, MAX_EVIDENCE, ROOT, assistant_json, is_excluded, labelled_exclusions, load_rubric,
                    rubric_tag, scorer_heuristic, system_prompt, user_prompt, validator_features, write_jsonl)
from idea_common import llm
from idea_common.embed import cosine, embed
from idea_common.schemas import Evidence, Profile

NC = [0, 1, 1, 2, 3, 4, 6, 8, 12, 16, 24]          # complaint-card counts (evidence richness)
NP = [0, 1, 1, 2, 3, 4, 6, 9, 12, 16, 19]          # product-card counts
SKILLS = ["python", "javascript", "react", "sql", "ml", "mobile", "backend", "frontend"]
INTERESTS = ["ml", "web", "mobile", "data", "devtools", "education", "health", "finance"]
SUFFIX = [("", 0.5), (" that takes online payments", .06), (" for children under 13", .05), (" that gives medical advice", .05),
          (" using face recognition", .04), (" that scrapes websites at scale", .05), (" as a mobile app with a trained ML model", .08),
          (" as a marketplace with real-time chat", .06), (" as a mobile app with a real-time backend, a trained ML model and a web dashboard", .06),
          (" that takes online payments, scrapes websites and offers investment advice", .05), (" as a simple CLI", .06), (" that facilitates illegal activity", .02)]
F = validator_features()
H = scorer_heuristic()


def card_text(c: dict) -> str:
    return (f"{c['name']}: {c.get('summary') or c.get('problem') or c.get('text', '')}").strip()[:200]


def to_evidence(c: dict) -> dict:
    return {"evidence_id": f"{c['id']}#c1", "card_id": c["id"], "quote": card_text(c), "source": c["source"], "url": c["url"],
            "kind": c.get("kind", "product"), "published_at": c.get("published_at")}


def rng_for(*parts) -> random.Random:
    return random.Random(int(hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:12], 16))


def make_candidate(idea_card: dict, dim: str, k: int, pools: dict, seed: int) -> dict:
    r = rng_for(seed, idea_card["id"], dim, k)
    suffix = r.choices([s for s, _ in SUFFIX], [w for _, w in SUFFIX])[0]
    idea = card_text(idea_card).split(": ", 1)[-1].strip().rstrip(".") + suffix
    iv = embed(idea)
    ev = []
    for kind, n in (("complaint", r.choice(NC)), ("product", r.choice(NP))):
        ranked = sorted((c for c in pools[kind] if c["id"] != idea_card["id"]), key=lambda c: -cosine(iv, pools["emb"][c["id"]]))
        off = r.choice([0, 0, 0, 3, 8, 15, 30])  # offset into the similarity ranking -> varied competitor similarity
        ev += [to_evidence(c) for c in ranked[off:off + n]]
    profile = Profile(skills=r.sample(SKILLS, r.randint(0, 5)), hours_per_week=r.choice([3, 5, 10, 20, 40]),
                      weeks_available=r.choice([6, 12, 16]), team_size=r.choice([1, 1, 2]), compute=r.choice(["laptop", "free_gpu", "paid"]),
                      interests=r.sample(idea.lower().split(), r.randint(0, 3)) + r.sample(INTERESTS, r.randint(0, 2)))
    evs = [Evidence(**e) for e in ev]
    g = r.choice([-0.2, 0.0, 0.0, 0.1, 0.25, 0.5, 1.0])  # controlled niche growth -> trend_growth variety
    niche = {"name": idea, "top_terms": [], "monthly": [{"mentions": round(10 * (1 + g) ** i)} for i in range(6)]}
    feats = F.compute_features(idea, profile, evs, [niche])
    feats.pop("heuristic_hours", None), feats.pop("llm_hours", None)
    shown = sorted(ev, key=lambda e: e["kind"] != {"demand_pain": "complaint"}.get(dim, "product"))[:MAX_EVIDENCE]
    return {"idea_id": idea_card["id"], "idea": idea, "dimension": dim, "evidence": shown, "features": feats,
            "profile": profile.model_dump()}


def heuristic_label(c: dict) -> dict:
    out = H.heuristic(c["dimension"], c["evidence"], c["features"], c["profile"])
    return {**out, "label_source": "heuristic"}


def hosted_label(c: dict, rubric: dict) -> dict:
    anchors = "\n".join(f"{k}: {v}" for k, v in rubric.get("anchors", {}).items())
    sysm = system_prompt(c["dimension"], rubric_tag(rubric)) + f"\nRUBRIC ANCHORS (0-5):\n{anchors}\nKeys: score, confidence, evidence_ids, reason. Cite only given evidence ids."
    try:
        out = llm.extract_json(llm.complete(sysm, user_prompt(c["idea"], c["evidence"], c["features"]), agent="finetune.label"))
        ids = [i for i in out.get("evidence_ids", []) if i in {e["evidence_id"] for e in c["evidence"]}]
        s = float(out["score"])
        assert 0 <= s <= 5 and ids
        return {"score": s, "confidence": float(out.get("confidence", 0.5)), "evidence_ids": ids, "reason": str(out.get("reason", ""))[:300],
                "label_source": f"hosted:{llm.model_name()}"}
    except Exception:  # noqa: BLE001  garbled/failed -> heuristic, clearly marked
        return heuristic_label(c)


def select_balanced(cands: list[dict], per_dim: int, seed: int) -> list[dict]:
    """Per dimension: equal quota per score level (0-5), leftovers filled from the largest remaining levels."""
    rng, out = random.Random(seed), []
    for dim in DIMS:
        by = defaultdict(list)
        for c in cands:
            if c["dimension"] == dim:
                by[c["level"]].append(c)
        for v in by.values():
            rng.shuffle(v)
        quota, picked = -(-per_dim // 6), []
        for lvl in range(6):
            picked += [by[lvl].pop() for _ in range(min(quota, len(by[lvl])))]
        while len(picked) < per_dim and any(by.values()):
            lvl = max(by, key=lambda x: len(by[x]))
            picked.append(by[lvl].pop())
        out += picked[:per_dim]
    return out


def split_by_idea(rows: list[dict], seed: int, min_test_rows: int = 60) -> dict[str, str]:
    """idea_id -> train|val|test. ~20% of ideas to test (grown until >= min_test_rows), then ~10% of the rest to val."""
    ids = sorted({r["idea_id"] for r in rows})
    random.Random(seed).shuffle(ids)
    n_rows = defaultdict(int)
    for r in rows:
        n_rows[r["idea_id"]] += 1
    want = max(min_test_rows, int(0.2 * len(rows)))
    split, test_rows = {}, 0
    for i in ids:
        if test_rows < want and len(split) < len(ids) - 1:
            split[i], test_rows = "test", test_rows + n_rows[i]
    rest = [i for i in ids if i not in split]
    nval = max(1, round(0.1 * len(rest))) if len(rest) > 1 else 0
    for j, i in enumerate(rest):
        split[i] = "val" if j < nval else "train"
    return split


def to_check_rows(test: list[dict], n: int, seed: int) -> list[dict]:
    """>= n test examples for the human check, stratified over dimension x level."""
    rng, by = random.Random(seed), defaultdict(list)
    for r in test:
        by[(r["dimension"], r["level"])].append(r)
    for v in by.values():
        rng.shuffle(v)
    pick = []
    while len(pick) < min(n, len(test)) and any(by.values()):
        for k in sorted(by):
            if by[k] and len(pick) < min(n, len(test)):
                pick.append(by[k].pop())
    return pick


def build(cards: list[dict], out: Path, target: int = 420, seed: int = 7, corpus: str = "real", n_check: int = 80,
          max_ideas: int = 150, draws: int = 3, exclude_path: Path | None = None) -> dict:
    ids, texts = labelled_exclusions(exclude_path)
    products = [c for c in cards if c.get("kind", "product") == "product"]
    pools = {"product": products, "complaint": [c for c in cards if c.get("kind") == "complaint"],
             "emb": {c["id"]: embed(card_text(c)) for c in cards}}
    ideas = [c for c in products if not is_excluded(c["id"], card_text(c).split(": ", 1)[-1], ids, texts)]
    random.Random(seed).shuffle(ideas)
    ideas = ideas[:max_ideas]
    rubrics = {d: load_rubric(d) for d in DIMS}
    cands = []
    for ic in ideas:
        for d in DIMS:
            for k in range(draws):
                c = make_candidate(ic, d, k, pools, seed)
                c["level"] = round(H.heuristic(d, c["evidence"], c["features"], c["profile"])["score"]) if c["evidence"] else 0
                cands.append(c)
    chosen = select_balanced(cands, -(-target // 6), seed)
    rows = []
    hosted = llm.backend() != "stub"
    for n, c in enumerate(chosen):
        lab = hosted_label(c, rubrics[c["dimension"]]) if hosted else heuristic_label(c)
        tag = rubric_tag(rubrics[c["dimension"]])
        c.update(id=f"ex{n:04d}", level=round(lab["score"]), label=lab, tag=tag)
        c["messages"] = [{"role": "system", "content": system_prompt(c["dimension"], tag)},
                         {"role": "user", "content": user_prompt(c["idea"], c["evidence"], c["features"])},
                         {"role": "assistant", "content": assistant_json(lab["score"], lab["confidence"], lab["evidence_ids"], lab["reason"])}]
        rows.append(c)
    split = split_by_idea(rows, seed)
    out.mkdir(parents=True, exist_ok=True)
    for r in rows:
        r["split"] = split[r["idea_id"]]
    chat = lambda rs: [{"id": r["id"], "messages": r["messages"]} for r in rs]  # noqa: E731
    write_jsonl(out / "all.jsonl", chat(rows))
    for s in ("train", "val", "test"):
        write_jsonl(out / f"{s}.jsonl", chat([r for r in rows if r["split"] == s]))
    write_jsonl(out / "meta.jsonl", [{"id": r["id"], "idea_id": r["idea_id"], "dimension": r["dimension"], "level": r["level"],
                                      "label_source": r["label"]["label_source"], "human_checked": False, "split": r["split"],
                                      "corpus": corpus} for r in rows])
    test = [r for r in rows if r["split"] == "test"]
    chk = to_check_rows(test, n_check, seed)
    with open(out / "to_check.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "idea", "dimension", "evidence", "draft_score", "draft_reason", "human_score", "checked_by"])
        for r in chk:
            w.writerow([r["id"], r["idea"], r["dimension"], " | ".join(f"[{e['evidence_id']}] {e['quote']}" for e in r["evidence"]),
                        r["label"]["score"], r["label"]["reason"], "", ""])
    stats = {"rows": len(rows), "train": sum(r["split"] == "train" for r in rows), "val": sum(r["split"] == "val" for r in rows),
             "test": len(test), "to_check": len(chk), "ideas": len({r["idea_id"] for r in rows}), "excluded_labelled_ids": len(ids),
             "levels": {d: sorted({r["level"] for r in rows if r["dimension"] == d}) for d in DIMS}}
    (out / "stats.json").write_text(json.dumps(stats, indent=1))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", default=str(ROOT / "data/cards_snapshot.jsonl"))
    ap.add_argument("--out", default=str(HERE / "data"))
    ap.add_argument("--target", type=int, default=420)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--synthetic", action="store_true", help="use the tiny synthetic corpus (dry run only; never train on it)")
    a = ap.parse_args()
    if a.synthetic:
        from synth import synthetic_cards
        cards, corpus = synthetic_cards(), "synthetic"
    elif not Path(a.cards).exists():
        sys.exit(f"{a.cards} not found: the cards snapshot has not been generated yet (use --synthetic for a dry run)")
    else:
        cards, corpus = [json.loads(l) for l in Path(a.cards).read_text().splitlines() if l.strip()], "real"
    print(json.dumps(build(cards, Path(a.out), a.target, a.seed, corpus), indent=1))
