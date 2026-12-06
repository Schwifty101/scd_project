"""Tool item -> Card. Pure functions (also used by jobs/ingestion)."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlparse

from idea_common.schemas import Card

PLATFORM = {"hn": "hackernews", "github": "github", "yc": "yc", "reddit": "reddit", "producthunt": "producthunt"}
TEXT_MAX = 600

NICHES = {  # ponytail: keyword heuristic, the analyst re-clusters properly later
    "devtools": r"developer|devops|\bapi\b|\bsdk\b|\bcli\b|github|compiler|debug|\bcode\b|programming|framework|database|open.source|kubernetes|docker",
    "education": r"education|learn|course|student|teacher|school|tutor|university|curriculum|\bedtech\b",
    "health": r"health|medical|patient|doctor|clinic|fitness|therapy|mental|wellness|diagnos|pharma|biotech",
    "fintech": r"fintech|payment|banking|invoice|accounting|\btax\b|crypto|lending|insurance|invest|finance|payroll",
    "productivity": r"productiv|calendar|notes?\b|todo|task manager|workflow|automation|scheduling|\bemail\b|meeting",
    "ai": r"\bai\b|\bllm|machine learning|\bgpt|neural|chatbot|copilot|generative|\bagents?\b|\bml\b",
    "climate": r"climate|carbon|energy|solar|battery|emission|sustainab|renewable|\bev\b|cleantech",
    "ecommerce": r"e-?commerce|shopify|marketplace|retail|checkout|inventory|storefront|\bshop",
    "security": r"security|privacy|vulnerab|encrypt|auth|password|malware|compliance|\bsoc ?2\b|phishing",
    "social": r"social|community|dating|messaging|creator|followers|network|forum",
    "legal": r"legal|lawyer|contract|attorney|\blaw\b|regulat",
    "hr": r"hiring|recruit|\bhr\b|talent|resume|job search|employee",
    "travel": r"travel|booking|hotel|flight|trip|tourism",
    "food": r"food|restaurant|recipe|grocery|meal|delivery",
    "gaming": r"\bgame|gaming|esports|\bplayer",
    "logistics": r"logistics|shipping|supply chain|freight|warehouse|fleet",
    "realestate": r"real estate|property|landlord|rental|tenant|mortgage",
    "media": r"video|podcast|music|newsletter|publish|streaming|\bblog",
}
_NICHE_RE = {k: re.compile(v, re.I) for k, v in NICHES.items()}
PROBLEM = re.compile(
    r"i wish|frustrat|annoy|pain point|painful|sick of|tired of|hate (?:that|how|when)|struggl|"
    r"is there (?:a|any)|looking for (?:a|an)|alternative to|doesn't work|too expensive|no good way|can't find|why is it so hard|biggest problem",
    re.I)


def norm_url(u: str) -> str:
    p = urlparse(u.strip())
    q = urlencode([(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "ref"))])
    host = p.netloc.lower().removeprefix("www.")
    return f"{host}{p.path.rstrip('/')}" + (f"?{q}" if q else "")


def card_id(url: str) -> str:
    return "card_" + hashlib.sha1(norm_url(url).encode()).hexdigest()[:10]


def niche_tags(text: str, extra: list[str] | None = None) -> list[str]:
    hay = text + " " + " ".join(extra or [])
    return [k for k, rx in _NICHE_RE.items() if rx.search(hay)][:4]


def kind_of(source: str, item: dict) -> str:
    title, text, meta = item.get("title", ""), item.get("text", ""), item.get("meta", {})
    if source == "hn":
        if title.lower().startswith("ask hn"):
            return "complaint"
        if title.lower().startswith("show hn"):
            return "product"
        return "complaint" if PROBLEM.search(f"{title} {text}") else "discussion"
    if source == "reddit":
        return "complaint" if PROBLEM.search(f"{title} {text}") else "discussion"
    return "product"  # github repos, yc companies, producthunt launches


def to_card(source: str, item: dict, fetched_at: str | None = None) -> Card | None:
    url = (item.get("url") or "").strip()
    text = (item.get("text") or "").strip()
    title = (item.get("title") or "").strip()
    if not url or not (title or text):
        return None
    meta = item.get("meta") or {}
    kind = kind_of(source, item)
    name = title or text[:80]
    tags = niche_tags(f"{title} {text}", meta.get("tags") if isinstance(meta.get("tags"), list) else meta.get("topics"))
    pub = (item.get("published_at") or "")[:10] or None
    return Card(
        id=card_id(url), name=name[:200], summary=text[:300], problem=text[:TEXT_MAX] if kind == "complaint" else "",
        niche_tags=tags, stage=str(meta.get("stage") or meta.get("batch") or "unknown"),
        source=PLATFORM[source], url=url, published_at=pub,
        fetched_at=fetched_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        text=(f"{title}. {text}" if title and text else title or text)[:TEXT_MAX], kind=kind)
