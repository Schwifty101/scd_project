"""Screenshot helper. Terminal output -> dark terminal-style PNG; web pages -> real browser PNG.
Every shot appends "<file> | caption" to docs/screenshots/CAPTIONS.md (rewritten per run of a name).
Usage as a module: from shots import term, page.  CLI: python scripts/shots.py term <name> "<caption>" -- <shell cmd>
"""
from __future__ import annotations

import html
import re
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
CAPS = OUT / "CAPTIONS.md"
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# never let a secret reach an image
SECRET = re.compile(r"(gsk_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}|ghp_[A-Za-z0-9]{10,}|sk-[A-Za-z0-9]{20,})")


def _caption(name: str, caption: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lines = [l for l in CAPS.read_text().splitlines()] if CAPS.exists() else ["# Screenshot captions", ""]
    lines = [l for l in lines if not l.startswith(f"- `{name}.png`")]
    lines.append(f"- `{name}.png` | {caption}")
    CAPS.write_text("\n".join(lines) + "\n")


def run(cmd: str, timeout: int = 300) -> str:
    p = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return (p.stdout + p.stderr).rstrip()


def term(name: str, caption: str, cmd: str | None = None, text: str | None = None, width: int = 1400,
         timeout: int = 300) -> str:
    """Run `cmd` (or use `text`) and render it as a terminal screenshot. Returns the captured text."""
    out = text if text is not None else run(cmd or "true", timeout)
    out = SECRET.sub("***", ANSI.sub("", out))
    shown = f"$ {cmd}\n{out}" if cmd else out
    doc = f"""<html><body style="margin:0;background:#1e1e2e">
<div style="font:12px/1.35 'SF Mono',Menlo,monospace;color:#cdd6f4;padding:14px 18px;white-space:pre;width:max-content;min-width:{width-40}px">
<div style="color:#a6adc8;margin-bottom:8px">&#9679; &#9679; &#9679;&nbsp; {html.escape(caption)}</div>{html.escape(shown)}</div></body></html>"""
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": width, "height": 200}, device_scale_factor=1.5)
        pg.set_content(doc)
        pg.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
        b.close()
    _caption(name, caption)
    return out


def page(name: str, caption: str, url: str, width: int = 1280, height: int = 800, actions=None,
         full: bool = True, headers: dict | None = None) -> None:
    """Open `url` in Chromium; `actions(pg)` may drive the UI before the shot."""
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": width, "height": height}, extra_http_headers=headers or {})
        pg = ctx.new_page()
        pg.goto(url, wait_until="networkidle")
        if actions:
            actions(pg)
        pg.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
        b.close()
    _caption(name, caption)


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "term" and "--" in sys.argv:
        i = sys.argv.index("--")
        print(term(sys.argv[2], sys.argv[3], " ".join(sys.argv[i + 1:])))
    else:
        sys.exit(__doc__)
