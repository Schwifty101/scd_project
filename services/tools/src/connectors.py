"""One async function per source: (tools, FetchRequest) -> list of {title,text,url,published_at,meta}. All HTTP via tools.http."""
from __future__ import annotations

import base64
import os
import re
from datetime import datetime, timezone
from html.parser import HTMLParser

from .sanitise import strip_html

TEXT_MAX = 2000


def _iso(ts) -> str | None:
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).isoformat()
    except (TypeError, ValueError):
        return None


def _block(reason):
    from .core import Blocked
    return Blocked(reason)


async def hn(t, req):
    p = req.params
    path = "search" if p.get("sort") == "relevance" else "search_by_date"
    qp = {"query": req.query, "tags": p.get("tags", "story"), "hitsPerPage": min(req.limit, 100), "page": p.get("page", 0)}
    if p.get("numericFilters"):  # e.g. "created_at_i>1700000000,created_at_i<1710000000"
        qp["numericFilters"] = p["numericFilters"]
    r = await t.http(f"https://hn.algolia.com/api/v1/{path}", req.run_id, params=qp)
    r.raise_for_status()
    out = []
    for h in r.json().get("hits", []):
        oid = h.get("objectID", "")
        hn_url = f"https://news.ycombinator.com/item?id={oid}"
        is_c = h.get("comment_text") is not None
        out.append({
            "title": (h.get("story_title") if is_c else h.get("title")) or "",
            "text": strip_html(h.get("comment_text") if is_c else (h.get("story_text") or ""))[:TEXT_MAX],
            "url": hn_url if is_c else (h.get("url") or hn_url),
            "published_at": h.get("created_at"),
            "meta": {"type": "comment" if is_c else "story", "id": oid, "points": h.get("points") or 0,
                     "num_comments": h.get("num_comments") or 0, "hn_url": hn_url},
        })
    return out


async def github(t, req):
    p = req.params
    qp = {"q": req.query or "stars:>50", "sort": p.get("sort", "stars"), "order": "desc",
          "per_page": min(req.limit, 100), "page": p.get("page", 1)}
    h = {"Accept": "application/vnd.github+json"}
    if os.getenv("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    r = await t.http("https://api.github.com/search/repositories", req.run_id, params=qp, headers=h)
    if r.status_code in (403, 429):
        raise _block(f"github rate limited ({r.status_code})")
    r.raise_for_status()
    return [{"title": i["full_name"], "text": (i.get("description") or "")[:TEXT_MAX], "url": i["html_url"],
             "published_at": i.get("created_at"),
             "meta": {"stars": i.get("stargazers_count", 0), "language": i.get("language"),
                      "topics": i.get("topics", []), "forks": i.get("forks_count", 0)}}
            for i in r.json().get("items", [])]


async def yc(t, req):
    if "yc" not in t.blob:
        r = await t.http("https://yc-oss.github.io/api/companies/all.json", req.run_id)
        r.raise_for_status()
        t.blob["yc"] = sorted(r.json(), key=lambda c: c.get("launched_at") or 0, reverse=True)
    terms = req.query.lower().split()
    out = []
    skip = int(req.params.get("offset", 0))
    min_ts = int(req.params.get("min_launched_at", 0))
    for c in t.blob["yc"]:
        if (c.get("launched_at") or 0) < min_ts:
            continue
        hay = " ".join([c.get("name", ""), c.get("one_liner") or "", c.get("long_description") or "", " ".join(c.get("tags", []))]).lower()
        if not all(w in hay for w in terms):
            continue
        if skip > 0:
            skip -= 1
            continue
        out.append({"title": c.get("name", ""),
                    "text": ((c.get("one_liner") or "") + ". " + (c.get("long_description") or ""))[:TEXT_MAX],
                    "url": c.get("website") or c.get("url") or "", "published_at": _iso(c.get("launched_at")),
                    "meta": {"batch": c.get("batch"), "industry": c.get("industry"), "tags": c.get("tags", []),
                             "team_size": c.get("team_size"), "status": c.get("status"), "stage": c.get("stage"),
                             "yc_url": c.get("url")}})
        if len(out) >= req.limit:
            break
    return out


async def reddit(t, req):
    cid, sec = os.getenv("REDDIT_CLIENT_ID"), os.getenv("REDDIT_CLIENT_SECRET")
    if not (cid and sec):
        raise _block("no credentials")
    auth = base64.b64encode(f"{cid}:{sec}".encode()).decode()
    tok = await t.http("https://www.reddit.com/api/v1/access_token", req.run_id, method="POST",
                       headers={"Authorization": f"Basic {auth}"}, data={"grant_type": "client_credentials"})
    tok.raise_for_status()
    r = await t.http("https://oauth.reddit.com/search", req.run_id,
                     params={"q": req.query, "limit": min(req.limit, 100), "sort": "new", "type": "link"},
                     headers={"Authorization": f"Bearer {tok.json()['access_token']}"})
    r.raise_for_status()
    return [{"title": d["title"], "text": (d.get("selftext") or "")[:TEXT_MAX], "url": "https://www.reddit.com" + d["permalink"],
             "published_at": _iso(d.get("created_utc")), "meta": {"subreddit": d.get("subreddit"), "score": d.get("score", 0)}}
            for d in (c["data"] for c in r.json()["data"]["children"])]


async def producthunt(t, req):
    tok = os.getenv("PRODUCTHUNT_TOKEN")
    if not tok:
        raise _block("no credentials")
    q = "query($n:Int!){posts(first:$n,order:NEWEST){edges{node{name tagline description url createdAt votesCount}}}}"
    r = await t.http("https://api.producthunt.com/v2/api/graphql", req.run_id, method="POST",
                     headers={"Authorization": f"Bearer {tok}"}, json_body={"query": q, "variables": {"n": min(req.limit, 50)}})
    r.raise_for_status()
    return [{"title": n["name"], "text": ((n.get("tagline") or "") + ". " + (n.get("description") or ""))[:TEXT_MAX],
             "url": n["url"], "published_at": n.get("createdAt"), "meta": {"votes": n.get("votesCount", 0)}}
            for n in (e["node"] for e in r.json()["data"]["posts"]["edges"])]


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip, self.title, self.in_title, self.parts = 0, "", False, []

    def handle_starttag(self, tag, a):
        self.skip += tag in ("script", "style")
        self.in_title = tag == "title"

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style") and self.skip > 0
        if tag == "title":
            self.in_title = False

    def handle_data(self, d):
        if self.in_title:
            self.title += d
        elif not self.skip:
            self.parts.append(d)


async def web(t, req):
    if not req.url:
        raise _block("url required for source=web")
    r = await t.http(req.url, req.run_id, robots=True)
    r.raise_for_status()
    p = _Text()
    p.feed(r.text[:300_000])
    text = re.sub(r"\s+", " ", " ".join(p.parts)).strip()[:TEXT_MAX * 2]
    return [{"title": p.title.strip(), "text": text, "url": req.url, "published_at": None, "meta": {}}]


CONNECTORS = {"hn": hn, "github": github, "yc": yc, "reddit": reddit, "producthunt": producthunt, "web": web}
