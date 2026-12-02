#!/usr/bin/env python3
"""Fetch every feed in sources.json and write docs/data/news.json.

Standard library only, so it runs anywhere Python 3.9+ is installed:

    python3 build.py            # fetch everything, write docs/data/news.json
    python3 build.py --days 14  # keep a shorter history
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import email.utils
import gzip
import hashlib
import html
import html.entities
import json
import re
import sys
import time
import urllib.parse
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import summarize

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "sources.json"
OUT = ROOT / "docs" / "data" / "news.json"
USER_AGENT = "Mozilla/5.0 (compatible; daily-ai-updates/1.0; personal RSS reader)"
TIMEOUT = 20
DEFAULT_MAX_ITEMS = 25

# ---------------------------------------------------------------------------
# Categories. Every item gets its source's default category, plus any of these
# whose keywords match the title or summary.
# ---------------------------------------------------------------------------
CATEGORIES = {
    "models": "New Models & Launches",
    "coding": "Claude Code & Codex",
    "safety": "Safety & Alignment",
    "industry": "Industry & Company News",
    "research": "Research",
    "videos": "Videos & Tutorials",
}

MODEL_NAMES = (
    r"gpt-?\d|\bo[1-9](-mini|-pro)?\b|chatgpt|sora|claude (opus|sonnet|haiku|fable)|"
    r"\b(opus|sonnet|haiku|fable) \d|gemini( \d| ultra| pro| flash)|gemma|veo \d|imagen|"
    r"llama ?\d|grok ?\d|mistral (large|medium|small)|magistral|codestral|qwen|deepseek|"
    r"kimi|\bnova (pro|lite|premier|act|sonic)|phi-\d|nemotron|olmo|midjourney|flux"
)
LAUNCH_WORDS = (
    r"\b(introduc\w*|launch\w*|releas\w*|unveil\w*|announc\w*|debut\w*|now available|"
    r"rolls? out|rolling out|open[- ]?weights?|open[- ]?sources?d?|new model|frontier model|"
    r"model card|system card|upgrades?|now in|new features?|coming to|expands? to|available (in|on|to))\b"
)
NOT_LAUNCH_RE = re.compile(r"\b(ipo|public offering|roadshow|funding|earnings|partnership|lawsuit|hiring)\b", re.I)
LABS = {"OpenAI", "Anthropic", "Google", "Meta", "Amazon", "Microsoft", "NVIDIA", "xAI", "Mistral", "Hugging Face"}
RULES = {
    "safety": re.compile(
        r"\b(ai safety|alignment|aligned|misalign\w*|interpretab\w*|x-risk|existential|doom\w*|"
        r"jailbreak\w*|red[- ]team\w*|decepti\w*|scheming|sandbagging|superintelligen\w*|"
        r"catastroph\w*|bioweapon\w*|bio-?risk|cyberattack\w*|regulat\w*|ai act|governance|"
        r"deepfake\w*|surveillance|reward hacking|sycophan\w*|takeover|p\(doom\)|"
        r"job loss\w*|layoffs? due|lawsuit\w*|copyright|responsible scaling|preparedness|"
        r"safeguards?|model welfare|dystopi\w*|ai risk\w*|ai threat\w*|guardrails?|whistleblow\w*)\b",
        re.I,
    ),
    # Matched against the title only (summaries of general news mention
    # "Copilot" or "MCP" in passing far too often).
    "coding": re.compile(
        r"(claude code|\bcodex\b|cursor\b|github copilot|copilot (cli|agent|workspace)|windsurf|"
        r"vibe[- ]?cod\w*|coding agents?|agentic coding|ai coding|code review|model context protocol|"
        r"\bmcp\b|claude\.md|agents\.md|subagents?|\bdevin\b|aider|gemini cli|\bjules\b|\bkiro\b|"
        r"\bcline\b|agent skills|slash commands?|code cli|agent[- ]written code)",
        re.I,
    ),
    "industry": re.compile(
        r"\b(funding|raises?|raised|valuation|acqui\w*|ipo|partnership|partners with|pricing|"
        r"subscription|revenue|data ?cent(er|re)s?|gpus?|chips?|layoffs?|hires?|hiring|ceo|"
        r"deal|billion|investment|invests?|enterprise|startup|antitrust|stargate|compute)\b",
        re.I,
    ),
    "research": re.compile(
        r"\b(paper|arxiv|benchmark\w*|study|studies|research(ers)?|dataset|evals?|"
        r"evaluation|reasoning|reinforcement learning|rlhf|scaling laws?|pretrain\w*|"
        r"fine-?tun\w*|interpretab\w*)\b",
        re.I,
    ),
}
TIP_RE = re.compile(
    r"\b(tips?|tricks?|how (i|to|we|\w+ (actually )?uses?)|guide|workflows?|best practices?|tutorials?|"
    r"walkthrough|set ?up|playbook|lessons|cheat ?sheet|patterns?|hacks?|getting started|deep dive|"
    r"course|explore|inside|ways? to|using|uses|use \w+ with|turns? .{1,40} into|secrets?|mistakes|habits|"
    r"skills?|plugins?|hooks?|subagents?|prompt(s|ing)?|context engineering|configur\w*|lock it down|"
    r"back up|cooking with|ship\w*)\b",
    re.I,
)
AI_RE = re.compile(
    r"\b(ai|a\.i\.|artificial intelligence|llms?|gpt|genai|generative|machine learning|"
    r"neural|model|models|agent\w*|chatbot|claude|gemini|openai|anthropic|copilot|"
    r"deep learning|inference|alexa\+?|bedrock|nova)\b",
    re.I,
)
MODEL_RE = re.compile(MODEL_NAMES, re.I)
LAUNCH_RE = re.compile(LAUNCH_WORDS, re.I)
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)


def categorize(title: str, summary: str, default: str, source_type: str, org: str = "") -> list[str]:
    """default is the source's category, or "auto" to rely on keywords only."""
    text = f"{title} {summary}"
    cats = set() if default == "auto" else {default}
    if NOT_LAUNCH_RE.search(title):
        pass
    elif MODEL_RE.search(title) and (LAUNCH_RE.search(title) or default == "models"):
        cats.add("models")
    elif default != "coding" and LAUNCH_RE.search(title) and (org in LABS or re.search(r"\bmodels?\b", text, re.I)):
        cats.add("models")
    for cat, rx in RULES.items():
        # Safety keywords are specific enough to match in the summary too;
        # everything else only counts when it is in the title.
        haystack = text if cat == "safety" else title
        if rx.search(haystack):
            cats.add(cat)
    if re.search(r"\b(claude code|codex)\b", summary, re.I) and re.search(r"\b(claude|codex|agent|cod(e|ing))", title, re.I):
        cats.add("coding")
    if source_type == "youtube":
        cats.add("videos")
    if not cats:
        cats.add("industry")
    order = list(CATEGORIES)
    return sorted(cats, key=order.index)


# ---------------------------------------------------------------------------
# Fetching and parsing
# ---------------------------------------------------------------------------
def fetch(url: str, attempts: int = 2) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip" or data[:2] == b"\x1f\x8b":
                    data = gzip.decompress(data)
                return data.lstrip(b"\xef\xbb\xbf \t\r\n")
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == attempts - 1:
                raise
            time.sleep(1.5)
    raise RuntimeError("unreachable")


def clean_text(raw: str | None, limit: int = 320) -> str:
    if not raw:
        return ""
    text = html.unescape(TAG_RE.sub(" ", html.unescape(raw)))
    text = WS_RE.sub(" ", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0] + "…"
    return text


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        dt = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        dt = None
    if dt is None:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _fix_entities(data: bytes) -> bytes:
    """Replace HTML-only entities (&nbsp; etc.) that make strict XML parsers fail."""
    text = data.decode("utf-8", errors="replace")

    def repl(m: re.Match) -> str:
        name = m.group(1)
        if name in ("amp", "lt", "gt", "quot", "apos"):
            return m.group(0)
        cp = html.entities.name2codepoint.get(name)
        return f"&#{cp};" if cp else "&amp;" + name + ";"

    text = re.sub(r"&([A-Za-z][A-Za-z0-9]*);", repl, text)
    text = re.sub(r"&(?![A-Za-z#][A-Za-z0-9]*;)", "&amp;", text)
    return text.encode("utf-8")


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag.split(":")[-1]


def child(el: ET.Element, *names: str) -> ET.Element | None:
    for c in el:
        if local(c.tag) in names:
            return c
    return None


def child_text(el: ET.Element, *names: str) -> str | None:
    c = child(el, *names)
    if c is None:
        return None
    return "".join(c.itertext()).strip() or None


def find_image(el: ET.Element, body: str | None) -> str | None:
    for node in el.iter():
        name = local(node.tag)
        if name == "thumbnail" and node.get("url"):
            return node.get("url")
        if name == "content" and node.get("url") and (node.get("medium") == "image" or "image" in (node.get("type") or "")):
            return node.get("url")
        if name == "enclosure" and "image" in (node.get("type") or "") and node.get("url"):
            return node.get("url")
    if body:
        m = IMG_RE.search(html.unescape(body))
        if m and m.group(1).startswith("http"):
            return m.group(1)
    return None


def parse_feed(data: bytes) -> list[dict]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        root = ET.fromstring(_fix_entities(data))
    entries = [e for e in root.iter() if local(e.tag) in ("item", "entry")]
    out = []
    for e in entries:
        title = child_text(e, "title") or ""
        link = None
        for c in e:
            if local(c.tag) != "link":
                continue
            href = c.get("href")
            if href and c.get("rel", "alternate") == "alternate":
                link = href
                break
            if href and not link:
                link = href
            elif not href and (c.text or "").strip():
                link = c.text.strip()
                break
        if not link:
            guid = child_text(e, "guid", "id")
            if guid and guid.startswith("http"):
                link = guid
        body = child_text(e, "description", "summary", "encoded", "content")
        if body is None:
            group = child(e, "group")  # YouTube puts the description in media:group
            if group is not None:
                body = child_text(group, "description")
        date = parse_date(child_text(e, "pubDate", "published", "updated", "date", "issued"))
        out.append({
            "title": clean_text(title, 220),
            "link": link,
            "summary": clean_text(body),
            "date": date,
            "image": find_image(e, body),
        })
    return out


def fetch_hn(src: dict, since: datetime) -> list[dict]:
    params = {
        "query": src.get("query", ""),
        "tags": src.get("tags", "story"),
        "numericFilters": f"points>={src.get('min_points', 20)},created_at_i>={int(since.timestamp())}",
        "hitsPerPage": "50",
        "restrictSearchableAttributes": "title",
        "typoTolerance": "false",
    }
    if not params["query"]:  # e.g. the current front page, filtered by title_regex below
        del params["query"], params["restrictSearchableAttributes"], params["typoTolerance"]
    must = re.compile(src.get("title_regex", re.escape(src.get("query", "").strip('"'))), re.I)
    url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(params)
    data = json.loads(fetch(url))
    out = []
    for h in data.get("hits", []):
        if not must.search(h.get("title") or ""):
            continue
        hn_link = f"https://news.ycombinator.com/item?id={h['objectID']}"
        out.append({
            "title": clean_text(h.get("title"), 220),
            "link": h.get("url") or hn_link,
            "summary": f"{h.get('points', 0)} points · {h.get('num_comments') or 0} comments on Hacker News",
            "date": parse_date(h.get("created_at")),
            "image": None,
            "discussion": hn_link,
            "points": h.get("points", 0),
            "comments": h.get("num_comments") or 0,
        })
    return out


def fetch_lobsters(src: dict, since: datetime) -> list[dict]:
    out = []
    for s in json.loads(fetch(src["url"])):
        out.append({
            "title": clean_text(s.get("title"), 220),
            "link": s.get("url") or s.get("comments_url"),
            "summary": f"{s.get('score', 0)} points · {s.get('comment_count', 0)} comments on Lobsters · "
                       + ", ".join(s.get("tags", [])),
            "date": parse_date(s.get("created_at")),
            "image": None,
            "discussion": s.get("comments_url"),
            "points": s.get("score", 0),
            "comments": s.get("comment_count", 0),
        })
    return out


def fetch_hf_papers(src: dict, since: datetime) -> list[dict]:
    out = []
    for d in json.loads(fetch("https://huggingface.co/api/daily_papers")):
        p = d.get("paper", {})
        if not p.get("id"):
            continue
        upvotes = p.get("upvotes", 0)
        if upvotes < src.get("min_points", 0):
            continue
        link = f"https://huggingface.co/papers/{p['id']}"
        out.append({
            "title": clean_text(d.get("title") or p.get("title"), 220),
            "link": link,
            "summary": clean_text(d.get("summary") or p.get("summary")),
            "date": parse_date(d.get("publishedAt") or p.get("publishedAt")),
            "image": d.get("thumbnail"),
            "points": upvotes,
            "comments": d.get("numComments", 0),
        })
    return out


FETCHERS = {"hn": fetch_hn, "lobsters": fetch_lobsters, "hf_papers": fetch_hf_papers}


def fetch_source(src: dict, since: datetime) -> tuple[dict, list[dict], str | None]:
    try:
        if src["type"] in FETCHERS:
            items = FETCHERS[src["type"]](src, since)
        else:
            items = parse_feed(fetch(src["url"]))
        return src, items, None
    except Exception as exc:  # one broken feed must never break the page
        return src, [], f"{type(exc).__name__}: {exc}"[:200]


META_TAG_RE = re.compile(r"<meta\s[^>]*>", re.I)
ATTR_RE = re.compile(r"""(property|name|content)\s*=\s*["']([^"']*)["']""", re.I)


def page_meta(url: str) -> dict:
    """Read the og:image / og:description that sites publish for link previews."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        if "html" not in (resp.headers.get("Content-Type") or "html"):
            return {}
        head = resp.read(300_000).decode("utf-8", errors="replace")
    meta = {}
    for tag in META_TAG_RE.findall(head):
        attrs = {k.lower(): v for k, v in ATTR_RE.findall(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if "content" not in attrs:
            continue
        if key in ("og:image", "twitter:image", "twitter:image:src") and "image" not in meta:
            meta["image"] = urllib.parse.urljoin(url, html.unescape(attrs["content"]))
        elif key in ("og:description", "description", "twitter:description") and "description" not in meta:
            meta["description"] = clean_text(attrs["content"])
    return meta


def enrich_with_page_meta(items: list[dict], now: datetime, quiet: bool, max_fetches: int = 300) -> None:
    """Give recent stories a preview image (for the swipe view) and give
    Hacker News / Lobsters links a real summary instead of "123 points"."""
    recent = now - timedelta(days=10)
    todo = [
        it for it in items
        if not it.get("meta_checked") and it["kind"] != "video"
        and (not it.get("image") or it["kind"] == "discussion")
        and (parse_date(it["date"]) or now) >= recent
        and it["link"].startswith("http") and "news.ycombinator.com" not in it["link"]
    ]
    todo.sort(key=lambda it: it["date"], reverse=True)
    todo = todo[:max_fetches]

    def work(it: dict) -> tuple[dict, dict]:
        try:
            return it, page_meta(it["link"])
        except Exception:
            return it, {}

    found = 0
    with cf.ThreadPoolExecutor(max_workers=16) as pool:
        for it, meta in pool.map(work, todo):
            it["meta_checked"] = True
            img = meta.get("image", "")
            if img.startswith("http") and not it.get("image"):
                it["image"] = img
                found += 1
            if it["kind"] == "discussion" and len(meta.get("description", "")) > 40:
                it["summary"] = meta["description"]
                it["summary_from_page"] = True
    if not quiet and todo:
        print(f"Fetched link previews for {len(todo)} stories ({found} new images)", file=sys.stderr)


def item_id(link: str, title: str) -> str:
    key = (link or title).split("#")[0].rstrip("/").lower()
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def build(days: int = 30, quiet: bool = False) -> dict:
    cfg = json.loads(SOURCES.read_text())
    sources = cfg["sources"]
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    previous: dict[str, dict] = {}
    if OUT.exists():
        try:
            for it in json.loads(OUT.read_text()).get("items", []):
                previous[it["id"]] = it
        except (ValueError, KeyError):
            previous = {}

    items: dict[str, dict] = {}
    status = []
    started = time.time()
    with cf.ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(fetch_source, s, since) for s in sources]
        for fut in cf.as_completed(futures):
            src, raw_items, err = fut.result()
            source_type = "youtube" if "youtube.com" in src.get("url", "") else src["type"]
            kept = 0
            limit = src.get("max_items", DEFAULT_MAX_ITEMS)
            raw_items.sort(key=lambda r: r["date"] or now, reverse=True)
            for r in raw_items:
                if kept >= limit:
                    break
                if not r["title"] or not r["link"]:
                    continue
                if src.get("skip_prerelease") and re.search(r"alpha|beta|rc\d|-rc|nightly", r["title"], re.I):
                    continue
                iid = item_id(r["link"], r["title"])
                prev = previous.get(iid)
                date = r["date"] or (parse_date(prev["date"]) if prev else None) or now
                if date < since:
                    continue
                if date > now + timedelta(hours=2):
                    date = now
                if src.get("require_ai") and not AI_RE.search(f"{r['title']} {r['summary']}"):
                    continue
                cats = categorize(r["title"], r["summary"], src["category"], source_type, src["org"])
                title = r["title"]
                if src["name"].endswith("releases") and not title.lower().startswith(src["name"].split()[0].lower()):
                    title = f"{src['name'].replace(' releases', '')} {title}"
                item = {
                    "id": iid,
                    "title": title,
                    "link": r["link"],
                    "summary": r["summary"],
                    "date": date.isoformat(timespec="seconds"),
                    "first_seen": prev.get("first_seen") if prev else now.isoformat(timespec="seconds"),
                    "source": src["name"],
                    "org": src["org"],
                    "kind": "video" if source_type == "youtube" else ("discussion" if src["type"] in ("hn", "lobsters") else "article"),
                    "categories": cats,
                    "tip": "coding" in cats and bool(TIP_RE.search(r["title"])),
                }
                if r.get("image"):
                    item["image"] = r["image"]
                elif prev:
                    # Reuse the preview image / description fetched in an earlier run.
                    for key in ("image", "summary_from_page", "meta_checked", "ai_summary"):
                        if prev.get(key):
                            item[key] = prev[key]
                    if prev.get("summary_from_page"):
                        item["summary"] = prev["summary"]
                if r.get("discussion"):
                    item["discussion"] = r["discussion"]
                if r.get("points"):
                    item["points"] = r["points"]
                    item["comments"] = r.get("comments", 0)
                items[iid] = item
                kept += 1
            status.append({"source": src["name"], "org": src["org"], "ok": err is None, "count": kept, "error": err})
            if not quiet:
                mark = "ok " if err is None else "ERR"
                print(f"  [{mark}] {src['name']:<36} {kept:>3} items" + (f"  ({err})" if err else ""), file=sys.stderr)

    # Keep items from the last build whose feed failed this time, so a flaky
    # feed never makes stories vanish from the page.
    failed = {s["source"] for s in status if not s["ok"]}
    for iid, prev in previous.items():
        if iid not in items and prev.get("source") in failed:
            d = parse_date(prev.get("date"))
            if d and d >= since:
                items[iid] = prev

    # Drop near-duplicate headlines (same story syndicated by several outlets).
    seen_titles: dict[str, str] = {}
    for it in sorted(items.values(), key=lambda x: x["date"]):
        key = norm_title(it["title"])
        if key in seen_titles and it["kind"] != "video":
            items.pop(it["id"], None)
        else:
            seen_titles[key] = it["id"]

    enrich_with_page_meta(list(items.values()), now, quiet)
    summarize.summarize(list(items.values()), now, quiet)  # no-op unless OPENROUTER_API_KEY is set

    ordered = sorted(items.values(), key=lambda x: x["date"], reverse=True)
    result = {
        "generated_at": now.isoformat(timespec="seconds"),
        "build_seconds": round(time.time() - started, 1),
        "days": days,
        "categories": CATEGORIES,
        "sources": sorted(status, key=lambda s: s["source"]),
        "items": ordered,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    tmp.replace(OUT)
    if not quiet:
        ok = sum(s["ok"] for s in status)
        print(f"Wrote {len(ordered)} items from {ok}/{len(status)} sources to {OUT.relative_to(ROOT)} "
              f"in {result['build_seconds']}s", file=sys.stderr)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="how many days of history to keep (default 30)")
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args()
    build(days=args.days, quiet=args.quiet)
