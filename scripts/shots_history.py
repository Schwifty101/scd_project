"""History + compare + Discover-results screens. Seeds data through the public API (auto-approving budget prompts,
which a human would click in the live panel), then drives the REAL UI to show History and the two-idea comparison.
Usage: .venv/bin/python scripts/shots_history.py [--base http://localhost:8080]
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from shots import OUT, _caption  # noqa: E402

IDEAS = ["A CLI tool that diffs two CSV files and reports added, removed and changed rows with column-level changes.",
         "A browser extension that summarises long GitHub issue threads for maintainers triaging bug reports."]


def wait_done(c: httpx.Client, base: str, run_id: str, hdr: dict, timeout: int = 900) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        c.post(f"{base}/runs/{run_id}/approve", json={"decision": "approve"}, headers=hdr)  # no-op when nothing is pending
        r = c.get(f"{base}/runs/{run_id}", headers=hdr).json()
        if r.get("status") in ("done", "partial", "error"):
            return r
        time.sleep(4)
    raise TimeoutError(run_id)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8080")
    ap.add_argument("--email", default="", help="reuse an already seeded user (skips seeding)")
    a = ap.parse_args()
    api = a.base + "/api"
    email, pw = a.email or f"history{random.randint(1000, 9999)}@example.com", "Passw0rd!demo"
    print("user", email)
    c = httpx.Client(timeout=60)
    if a.email:
        IDEAS.clear()
    tok = c.post(f"{api}/auth/login" if a.email else f"{api}/auth/register", json={"email": email, "password": pw}).json()
    tok = tok.get("token") or tok.get("access_token")
    hdr = {"authorization": f"Bearer {tok}"}
    if not a.email:
      c.put(f"{api}/profile", headers=hdr, json={"skills": ["python", "javascript", "react"], "interests": ["developer tools"],
                                                "hours_per_week": 10, "weeks_available": 12, "team_size": 2,
                                                "compute": "laptop", "goal": "portfolio"})
    for text in IDEAS:
        rid = c.post(f"{api}/validate", headers=hdr, json={"idea": text}).json()["run_id"]
        print("validate", wait_done(c, api, rid, hdr).get("status"))
    if not a.email:
        rid = c.post(f"{api}/discover", headers=hdr, json={"niche": "developer tools"}).json()["run_id"]
        print("discover", wait_done(c, api, rid, hdr).get("status"))
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
        pg.goto(a.base, wait_until="networkidle")
        pg.fill("#email", email)
        pg.fill("#password", pw)
        pg.click("#login")
        pg.wait_for_selector("#nav:not([hidden])", timeout=20000)
        pg.wait_for_timeout(2000)
        pg.click("[data-go=history]")
        pg.wait_for_selector("#history:not([hidden]) #ideas .pick", timeout=30000)
        OUT.mkdir(parents=True, exist_ok=True)
        pg.screenshot(path=str(OUT / "ui_discover_results.png"), full_page=True)
        _caption("ui_discover_results", "Discover results as stored ideas: system-generated ideas each with a verdict badge, listed in History next to the user's own (U2, U9)")
        picks = pg.locator("#ideas .pick")
        picks.nth(0).check()
        picks.nth(1).check()
        pg.click("#compare")
        pg.wait_for_selector("#cmp table", timeout=20000)
        pg.screenshot(path=str(OUT / "ui_history_compare.png"), full_page=True)
        _caption("ui_history_compare", "History of ideas and versions; two ideas compared on all six dimensions (U9)")
        b.close()
    print("done")


if __name__ == "__main__":
    main()
