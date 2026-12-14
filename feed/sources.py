"""Feed sources: publisher RSS, Google News search, news video channels, official alerts, leak-site claims.

Each fetcher returns (name, items). One source failing never stops the others.
"""
import calendar
import hashlib
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import quote_plus

import feedparser

from .common import NEWS_FEEDS, http_get
from . import tags

# (name, url, needs_au): needs_au=True for international publishers, so only Australian stories pass.
PUBLISHERS = [(n, u, n in {"DataBreaches.net", "Infosecurity Magazine"}) for n, u in NEWS_FEEDS] + [
    ("The Record", "https://therecord.media/feed", True),
    ("BleepingComputer", "https://www.bleepingcomputer.com/feed/", True),
    ("The Register", "https://www.theregister.com/security/headlines.atom", True),
    ("Crikey", "https://www.crikey.com.au/feed/", False),
    ("IT Brief Australia", "https://itbrief.com.au/feed", False),
    ("SecurityBrief Australia", "https://securitybrief.com.au/feed", False),
]
# Two OR-queries, run one at a time: Google News answers HTTP 429 to parallel requests.
GNEWS_QUERIES = ["(cyber attack OR hackers OR ransomware OR cyberattack) Australia",
                 "(data breach OR scam alert OR hacked) Australia"]
GNEWS_URL = "https://news.google.com/rss/search?q={q}+when:2d&hl=en-AU&gl=AU&ceid=AU:en"
VIDEO = [
    ("ABC News (Australia)", "https://www.youtube.com/feeds/videos.xml?channel_id=UCVgO39Bk5sMo66-6o6Spn6Q"),
    ("9 News Australia", "https://www.youtube.com/feeds/videos.xml?channel_id=UCIYLOcEUX6TbBo7HQVF2PKA"),
]
OFFICIAL = [
    ("ACSC alerts", "https://www.cyber.gov.au/rss/alerts"),
    ("ACSC news", "https://www.cyber.gov.au/rss/news"),
]
CLAIMS_URL = "https://api.ransomware.live/v2/recentvictims"

_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def clean(text, limit=300):
    return _SPACE.sub(" ", _TAGS.sub(" ", text or "")).strip()[:limit]


def item_id(url):
    return hashlib.sha1((url or "").strip().encode()).hexdigest()[:12]


def iso(entry):
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    if not t:
        return None
    return datetime.fromtimestamp(calendar.timegm(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make(title, url, source, kind, published, extra_text=""):
    text = f"{title} {extra_text}"
    cats = tags.categories(text, kind)
    return {
        "id": item_id(url),
        "title": clean(title, 220),
        "url": url,
        "source": source,
        "kind": kind,
        "published": published,
        "tags": cats,
        "severity": tags.severity(text, cats),
        "states": tags.states(text),
        "reports": 1,
    }


def parse_feed(content, source, kind, needs_au, split_publisher=False):
    out = []
    for e in feedparser.parse(content).entries:
        title, link, when = (e.get("title") or "").strip(), e.get("link"), iso(e)
        if not (title and link and when):
            continue
        summary = clean(e.get("summary") or "", 600)
        if kind == "official":
            relevant = True
        elif kind == "video":
            relevant = tags.is_relevant(title, needs_au=False)  # channel descriptions mention everything
        else:
            relevant = tags.is_relevant(f"{title} {summary}", needs_au)
        if not relevant:
            continue
        src = source
        if split_publisher:  # Google News titles end with " - Publisher"
            pub = (e.get("source") or {}).get("title")
            if pub and title.endswith(" - " + pub):
                title = title[: -len(pub) - 3]
            src = pub or source
        out.append(make(title, link, src, kind, when, summary))
    return out


def parse_claims(rows):
    out = []
    for r in rows or []:
        if (r.get("country") or "").upper() != "AU":
            continue
        name, group = (r.get("victim") or r.get("post_title") or "").strip(), (r.get("group") or "").strip()
        when = (r.get("discovered") or r.get("attackdate") or "")[:19].replace(" ", "T")
        if not (name and group and when):
            continue
        url = f"https://www.ransomware.live/group/{quote_plus(group)}#{quote_plus(name)}"
        it = make(f"{group} claims to have hit {name}", url, "ransomware.live", "claim", when + "Z")
        it["severity"] = "high"
        out.append(it)
    return out


def fetch_all(get=http_get, sleep=time.sleep):
    """Return (items, health). health: one row per source with ok, count and error."""
    jobs = [(n, u, "news", au, False) for n, u, au in PUBLISHERS]
    jobs += [(n, u, "video", False, False) for n, u in VIDEO]
    jobs += [(n, u, "official", False, False) for n, u in OFFICIAL]
    def run(job):
        name, url, kind, needs_au, split = job
        # cyber.gov.au often times out from GitHub runners: give official feeds 3 tries of 60 s.
        tries, wait = (3, 60) if kind == "official" else (1, 30)
        try:
            for attempt in range(tries):
                try:
                    r = get(url, timeout=wait)
                    r.raise_for_status()
                    break
                except Exception:
                    if attempt == tries - 1:
                        raise
            got = parse_feed(r.content, name, kind, needs_au, split)
            return got, {"name": name, "kind": kind, "ok": True, "count": len(got)}
        except Exception as exc:
            return [], {"name": name, "kind": kind, "ok": False, "count": 0, "error": str(exc)[:120]}

    items, health = [], []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for got, row in pool.map(run, jobs):
            items += got
            health.append(row)
    for n, q in enumerate(GNEWS_QUERIES, 1):
        if n > 1:
            sleep(2)
        got, row = run((f"Google News {n}", GNEWS_URL.format(q=quote_plus(q)), "news", True, True))
        items += got
        health.append(row)
    try:
        r = get(CLAIMS_URL, timeout=30)
        r.raise_for_status()
        got = parse_claims(r.json())
        items += got
        health.append({"name": "ransomware.live", "kind": "claim", "ok": True, "count": len(got)})
    except Exception as exc:
        health.append({"name": "ransomware.live", "kind": "claim", "ok": False, "count": 0, "error": str(exc)[:120]})
    return items, health
