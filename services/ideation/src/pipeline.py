"""M8 agents + debate loop. Each agent = small function, own prompt file, llm.complete with deterministic stub.

Rules: an idea is kept only if it cites real gap evidence ids, fits the hours budget and is not a near-copy of a KB
product. Skeptic objections count only if critic /check says they are evidence-backed; an idea is dropped only for a
supported objection with strength >= STRENGTH_THRESHOLD. Rounds hard-capped at 3 (HARD_ROUND_CAP; MAX_ROUNDS lower).
"""
import json
from idea_common.svc import repo_root
import os
import re
from pathlib import Path

from idea_common import llm
from idea_common.embed import cosine, embed
from idea_common.trace import emit

from .clients import call

HARD_ROUND_CAP = 3
N_IDEAS = 3
_PROMPTS = Path(os.getenv("PROMPTS_DIR", repo_root(__file__) / "prompts"))
_RANK = {"rising": 2, "flat": 1, "saturated": 0}


def env_f(k, d):
    return float(os.getenv(k, d))


class Ctx:
    def __init__(self, run_id: str):
        self.run_id, self.calls, self.max_calls = run_id, 0, int(os.getenv("MAX_LLM_CALLS", "40"))

    def trace(self, agent, kind, **kw):
        emit(self.run_id, agent, kind, **kw) if self.run_id else None

    @property
    def exhausted(self):
        return self.calls + 3 > self.max_calls  # room for one idea's llm calls


def prompt(name: str) -> str:
    f = _PROMPTS / f"ideation_{name}.md"
    return f.read_text() if f.exists() else f"ideation_{name} @v1 (prompt file missing)"


def ask(ctx: Ctx, agent: str, user: dict, stub, max_tokens=900):
    """One LLM call -> parsed JSON; falls back to the stub on unparsable output. ponytail: no repair loop."""
    ctx.calls += 1
    if ctx.calls > ctx.max_calls:
        raise RuntimeError("llm call cap reached")
    text = llm.complete(prompt(agent), json.dumps(user), run_id=ctx.run_id, agent=f"ideation.{agent}",
                        max_tokens=max_tokens, stub=stub)
    try:
        return llm.extract_json(text)
    except ValueError:
        ctx.trace(f"ideation.{agent}", "decision", output="unparsable llm output, used stub")
        return stub


def search(ctx, query, **kw):
    out = call("KB_URL", "POST", "/search", json={"query": query, "k": kw.pop("k", 5), **kw})
    ctx.trace("ideation.kb", "tool_call", tool="kb.search", input=query[:200], output=len(out.get("items", [])))
    return out.get("items", [])


def _words(text: str) -> set[str]:
    return {t.rstrip("s") for t in re.findall(r"[a-z0-9]{4,}", text.lower())}


# (1) niches + gaps
def pick_niches(ctx, profile, niche):
    if niche:
        names = [niche]
    else:
        niches = call("KB_URL", "GET", "/niches")
        niches = niches.get("niches", niches) if isinstance(niches, dict) else niches
        want = {w.lower() for w in profile.interests + profile.skills}

        def score(n):
            terms = {t.lower() for t in n.get("top_terms", []) + [n.get("name", "")]}
            return (_RANK.get(n.get("label"), 1) * 2 + len(want & terms) * 3
                    + sum(any(w in t for t in terms) for w in want))

        ranked = sorted(niches, key=lambda n: (-score(n), n.get("name", "")))
        stub = {"niches": [n["name"] for n in ranked if n.get("label") != "saturated"][:2]
                or [n["name"] for n in ranked[:1]]}
        got = ask(ctx, "picker", {"profile": profile.model_dump(), "niches": niches[:20]}, stub)
        valid = {n["name"] for n in niches}
        names = [x for x in got.get("niches", []) if x in valid][:2] or stub["niches"]
    ctx.trace("ideation.picker", "decision", output=names)
    gaps = []
    for n in names:
        gaps += [g for g in call("ANALYST_URL", "GET", "/gaps", params={"niche": n}) if g.get("evidence_ids")]
    if not gaps and niche:  # free-text niche ("developer tools") matches no cluster name: rank all gaps by word overlap
        want = _words(niche)
        scored = [(len(want & _words(f"{g['gap']} {g.get('niche', '')}")), g)
                  for g in call("ANALYST_URL", "GET", "/gaps") if g.get("evidence_ids")]
        gaps = [g for n, g in sorted(scored, key=lambda t: -t[0])[:8] if n]
    return names, gaps


# (2) ideator
def scope_for(hours: float) -> tuple[float, str]:
    est = round(min(0.6 * hours, 400), 1)
    scope = "single-feature CLI/script" if hours < 40 else "small web app MVP" if hours < 300 else "multi-feature product"
    return est, scope


def ideator(ctx, profile, gaps, n, avoid):
    hours = profile.total_hours
    est, scope = scope_for(hours)
    used = {a["title"] for a in avoid}
    stub_ideas = []
    for g in gaps:
        title = f"{g['niche'].title()}: fix \"{g['gap'][:40]}\""
        if title in used:
            continue
        stub_ideas.append({"title": title, "pitch": f"A {scope} that addresses: {g['gap']}", "niche": g["niche"],
                           "gap": g["gap"], "gap_evidence_ids": g["evidence_ids"], "est_hours": est, "scope": scope})
    got = ask(ctx, "ideator", {"gaps": gaps, "n": n, "hours_budget": hours, "avoid": avoid,
                               "profile": profile.model_dump()}, {"ideas": stub_ideas[:n]})
    return got.get("ideas", [])[:n]


def vet(ctx, idea, gaps, hours):
    """-> rejection reason or None."""
    real = {i for g in gaps for i in g["evidence_ids"]}
    ids = idea.get("gap_evidence_ids") or []
    if not ids or not set(ids) <= real:
        return "cites no real gap evidence ids"
    if float(idea.get("est_hours", 0)) > hours:
        return f"estimated {idea['est_hours']}h exceeds budget {hours}h"
    text = f"{idea['title']}. {idea['pitch']}"
    for it in search(ctx, text, kind="product", k=3):
        if cosine(embed(text), embed(it["quote"])) >= env_f("DUP_THRESHOLD", 0.6):
            return f"near-duplicate of existing product ({it['evidence_id']})"
    return None


# (3) gap analyst
def gap_analyst(ctx, idea):
    items = search(ctx, idea["gap"], kind="complaint", k=4)
    comp = [{"evidence_id": i["evidence_id"], "quote": i["quote"][:300]} for i in items]
    got = ask(ctx, "gap_analyst", {"idea": idea, "complaints": comp},
              {"missing_features": [c["quote"].split(".")[0][:100] for c in comp[:3]]})
    idea["complaints"] = comp
    idea["missing_features"] = got.get("missing_features", [])[:4]


# (4) skeptic
def skeptic(ctx, idea, evidence):
    text = f"{idea.get('title', '')}. {idea.get('pitch', '')}"
    ev = [e if isinstance(e, dict) else e.model_dump() for e in evidence]
    stub = {"objections": []}
    for e in ev:
        sim = cosine(embed(text), embed(e["quote"]))
        if e.get("kind") == "product" and sim >= 0.1:
            stub["objections"].append({"dimension": "competition", "strength": round(min(1.0, 0.5 + sim), 2),
                                       "claim": f"Existing product already covers this: {e['quote'][:120]}",
                                       "evidence_ids": [e["evidence_id"]]})
    got = ask(ctx, "skeptic", {"idea": idea, "evidence": ev}, stub)
    ok = {e["evidence_id"] for e in ev}
    return [o for o in got.get("objections", []) if o.get("evidence_ids") and set(o["evidence_ids"]) <= ok]


def run_ideas(run_id, profile, niche=None, rounds=3):
    ctx = Ctx(run_id)
    rounds = max(1, min(rounds or 3, HARD_ROUND_CAP, int(os.getenv("MAX_ROUNDS", HARD_ROUND_CAP))))
    max_steps = int(os.getenv("MAX_STEPS", "200"))
    names, gaps = pick_niches(ctx, profile, niche)
    kept, dropped, avoid, used = [], [], [], 0
    if not gaps:
        ctx.trace("ideation", "decision", output="no gaps found")
    for r in range(rounds):
        if not gaps or ctx.exhausted or len(kept) >= N_IDEAS:
            break
        used, changed = r + 1, False
        for idea in ideator(ctx, profile, gaps, N_IDEAS - len(kept), avoid):
            if ctx.exhausted or ctx.calls > max_steps:
                break
            avoid.append({"title": idea.get("title", "?")})
            why = vet(ctx, idea, gaps, profile.total_hours)
            if why:
                dropped.append({"title": idea.get("title", "?"), "reason": why, "objection_evidence_ids": []})
                ctx.trace("ideation.ideator", "decision", output={"rejected": idea.get("title"), "why": why})
                changed = True
                continue
            gap_analyst(ctx, idea)
            ev = search(ctx, idea["title"], kind="product", k=3) + [
                {"evidence_id": c["evidence_id"], "quote": c["quote"], "kind": "complaint"} for c in idea["complaints"]]
            objs = skeptic(ctx, idea, ev)
            checked = call("CRITIC_URL", "POST", "/check", json={"claims": [
                {"claim": o["claim"], "evidence_ids": o["evidence_ids"]} for o in objs]})["results"] if objs else []
            strong = [o for o, c in zip(objs, checked)
                      if c["supported"] and float(o.get("strength", 0)) >= env_f("STRENGTH_THRESHOLD", 0.7)]
            ctx.trace("ideation.critic", "decision", output={"objections": len(objs), "supported": sum(
                c["supported"] for c in checked), "strong": len(strong)})
            if strong:
                dropped.append({"title": idea["title"], "reason": strong[0]["claim"],
                                "objection_evidence_ids": strong[0]["evidence_ids"]})
                avoid[-1]["dropped"] = strong[0]["claim"]
                changed = True
            else:
                idea["dropped"] = False
                kept.append(idea)
                changed = True
        if not changed:
            break
    return {"ideas": kept, "dropped": dropped, "rounds_used": used}
