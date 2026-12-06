"""Drive the REAL UI (cluster ingress) with Playwright and capture the screens the report needs.
Usage: .venv/bin/python scripts/shots_ui.py [--base http://localhost:8080] [--only validate,discover,...]
Costs real model tokens (validate ~20k, discover more); the thin-evidence idea is cheap. Run sparingly.
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from shots import OUT, _caption  # noqa: E402

IDEA = ("A CLI tool that diffs two CSV files and reports added, removed and changed rows with column-level changes, "
        "aimed at data analysts who currently compare spreadsheets by hand.")
THIN = "Quantum-entangled sock sorting marketplace for left-handed Antarctic penguin accountants"


KEEP = False  # --keep: never overwrite an existing screenshot (re-run only the missing screens)


def snap(pg, name: str, caption: str, full: bool = True, locator: str | None = None) -> None:
    if KEEP and (OUT / f"{name}.png").exists():
        print("keep", name)
        return
    OUT.mkdir(parents=True, exist_ok=True)
    path = str(OUT / f"{name}.png")
    (pg.locator(locator).first.screenshot(path=path) if locator else pg.screenshot(path=path, full_page=full))
    _caption(name, caption)
    print("shot", name)


def fresh(pg) -> None:
    """Clear the previous run's output so a stale card can't satisfy the next wait."""
    pg.evaluate("['result','events','prompts'].forEach(i => { const e = document.getElementById(i); if (e) e.innerHTML = ''; })")


def drive_prompts(pg, until: str, timeout_s: int = 420, on_prompt=None) -> str:
    """Wait until selector `until` appears; auto-answer approval/question prompts. Returns 'done' or the prompt kind."""
    end = time.time() + timeout_s
    while time.time() < end:
        if pg.locator(until).count():
            return "done"
        if pg.locator(".prompt.approval").count():
            if on_prompt:
                on_prompt("approval")
            pg.locator(".prompt.approval .approve").first.click()
            pg.wait_for_timeout(500)
        if pg.locator(".prompt.question").count():
            pg.locator(".prompt.question .answer").first.fill("Target users are data analysts; keep scope small.")
            pg.locator(".prompt.question .send-answer").first.click()
            pg.wait_for_timeout(500)
        pg.wait_for_timeout(1500)
    raise TimeoutError(f"timeout waiting for {until}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8080")
    ap.add_argument("--only", default="")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--skip-whatif", action="store_true")
    a = ap.parse_args()
    global KEEP
    KEEP = a.keep
    only = set(filter(None, a.only.split(",")))
    want = lambda k: not only or k in only  # noqa: E731
    email, pw = f"student{random.randint(1000, 9999)}@example.com", "Passw0rd!demo"
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
        pg.goto(a.base, wait_until="networkidle")
        pg.fill("#email", email)
        pg.fill("#password", pw)
        snap(pg, "ui_login", "Sign up / log in screen (U1)", full=False)
        pg.click("#register")
        pg.wait_for_selector("#nav:not([hidden])", timeout=20000)

        pg.click("[data-go=profile]")
        pg.fill("#p_skills", "python, javascript, react")
        pg.fill("#p_interests", "developer tools, data")
        pg.fill("#p_hours_per_week", "10")
        pg.fill("#p_weeks_available", "12")
        pg.fill("#p_team_size", "2")
        pg.select_option("#p_goal", "portfolio")
        pg.select_option("#p_compute", "laptop")
        pg.click("#saveProfile")
        pg.wait_for_timeout(1200)
        snap(pg, "ui_profile", "Profile saved: skills, hours, team, goal (U1). Changing it changes later verdicts", full=False)

        if want("validate"):
            pg.click("[data-go=validate]")
            pg.fill("#idea", IDEA)
            fresh(pg)
            pg.click("#goValidate")
            pg.wait_for_selector("#events li", timeout=60000)
            pg.wait_for_timeout(4000)
            snap(pg, "ui_live_agents", "Live run: running agent, tool calls and spend appear as they happen (U3)", full=False)
            drive_prompts(pg, "#result .verdict")
            snap(pg, "ui_verdict_card", "Verdict card: verdict, gates, six scores with evidence links, weights, confidence, stability (U6)", locator="#result")

            if pg.locator("#result .challenge").count():
                pg.locator("#result .challenge").first.click()
                pg.wait_for_selector("#result .chal", timeout=120000)
                snap(pg, "ui_challenge", "Challenge pressed on a claim: the critic re-checks it against its evidence and defends or removes it (U8)", locator="#result")
            if pg.locator("#result .apply").count() and not a.skip_whatif:
                pg.locator("#result .apply").first.click()
                pg.wait_for_selector("#msg.ok:has-text('Applied')", timeout=900000)  # app opens the idea's versions view
                pg.wait_for_timeout(1500)
                snap(pg, "ui_whatif_v2", "'What would make this GO?': applying a change creates version 2, recomputed by the verdict engine (U7)", full=True)

        if want("thin"):
            pg.click("[data-go=validate]")
            pg.fill("#idea", THIN)
            fresh(pg)
            # the UI has no budget field: send the same call with a $0.02 cap so the real approval flow is triggered
            import json as _json
            def cap(route):
                body = _json.loads(route.request.post_data or "{}")
                body["budget_usd"] = 0.02
                route.continue_(post_data=_json.dumps(body))
            pg.route("**/api/validate", cap)
            pg.click("#goValidate")
            seen = {"approval": False}

            def on_prompt(kind):
                if not seen["approval"]:
                    seen["approval"] = True
                    snap(pg, "ui_approval_prompt", "Over budget (cap set to $0.02 for this run): the system states the cost and waits for Approve / Decline (U4)", full=False)
            drive_prompts(pg, "#result .verdict", on_prompt=on_prompt)
            snap(pg, "ui_insufficient_evidence", "INSUFFICIENT EVIDENCE: the card says what was missing and shows no guessed score (U10)", locator="#result")

        if want("discover"):
            pg.click("[data-go=discover]")
            pg.fill("#niche", "developer tools")
            pg.unroute("**/api/validate")
            fresh(pg)
            pg.click("#goDiscover")
            drive_prompts(pg, "#result .ranked", timeout_s=900)
            snap(pg, "ui_discover_results", "Discover: ranked list of ideas, each with a verdict and a short reason (U2)", locator="#result")

        if want("history"):
            pg.click("[data-go=history]")
            pg.wait_for_selector("#ideas .pick", timeout=20000)
            picks = pg.locator("#ideas .pick")
            if picks.count() >= 2:
                picks.nth(0).check()
                picks.nth(1).check()
                pg.click("#compare")
                pg.wait_for_selector("#cmp table", timeout=20000)
            snap(pg, "ui_history_compare", "History of ideas and versions; two ideas compared on all six dimensions (U9)", full=True)
        b.close()


if __name__ == "__main__":
    main()
