"""Feed sources: publisher RSS, Google News search, news video channels, official alerts, leak-site claims.

Each fetcher returns (name, items). One source failing never stops the others.
"""
import calendar
import hashlib
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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
# Google News requests run one at a time: it answers HTTP 429 to parallel requests.
# (query, needs_au). The search is scoped to Australia already, so most results skip the AU-word check:
# Google News gives only the headline, and many Australian headlines name no place.
GNEWS_QUERIES = [("(cyber attack OR hackers OR ransomware OR cyberattack) Australia", False),
                 ("(data breach OR scam alert OR hacked) Australia", False),
                 ('("cyber incident" OR "data leak" OR extortion OR compromised OR "stolen data") Australia', False),
                 # Cyber Daily (Australian cyber news) blocks direct RSS fetches; Google News carries it.
                 ("cyberdaily.com.au", True)]
GNEWS_URL = "https://news.google.com/rss/search?q={q}+when:2d&hl=en-AU&gl=AU&ceid=AU:en"
VIDEO = [
    ("ABC News (Australia)", "https://www.youtube.com/feeds/videos.xml?channel_id=UCVgO39Bk5sMo66-6o6Spn6Q"),
    ("9 News Australia", "https://www.youtube.com/feeds/videos.xml?channel_id=UCIYLOcEUX6TbBo7HQVF2PKA"),
]
# cyber.gov.au times out from GitHub runners, so ACSC alerts and news come through Google News.
ACSC_URL = "https://news.google.com/rss/search?q=site:cyber.gov.au+when:7d&hl=en-AU&gl=AU&ceid=AU:en"
GOOGLE = ([(f"Google News {n}", GNEWS_URL.format(q=quote_plus(q)), "news", au)
           for n, (q, au) in enumerate(GNEWS_QUERIES, 1)] + [("ACSC", ACSC_URL, "official", False)])
CLAIMS_URL = "https://api.ransomware.live/v2/recentvictims"
# Australian victims only. The global list scrolls past AU victims on busy nights. Limit: 1 request a minute.
CLAIMS_AU_URL = "https://api.ransomware.live/v2/countryvictims/AU"
CLAIMS_DAYS = 30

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
            if kind != "official":
                src = pub or source
        out.append(make(title, link, src, kind, when, summary))
    return out


def parse_claims(rows, now=None):
    """Leak-site claims. Two API shapes: recentvictims (victim, group) and countryvictims (post_title, group_name)."""
    now = now or datetime.now(timezone.utc)
    lo = (now - timedelta(days=CLAIMS_DAYS)).strftime("%Y-%m-%dT%H:%M:%S")
    out = []
    for r in rows or []:
        country = (r.get("country") or "").upper()
        site = (r.get("website") or r.get("domain") or "").strip().lower().rstrip("/")
        if country != "AU" and not (not country and site.endswith(".au")):
            continue
        name = (r.get("victim") or r.get("post_title") or "").strip()
        group = (r.get("group") or r.get("group_name") or "").strip()
        when = (r.get("discovered") or r.get("attackdate") or "")[:19].replace(" ", "T")
        if not (name and group and when) or when < lo:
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
    def run(job):
        name, url, kind, needs_au, split = job
        try:
            r = get(url, timeout=30)
            r.raise_for_status()
            got = parse_feed(r.content, name, kind, needs_au, split)
            return got, {"name": name, "kind": kind, "ok": True, "count": len(got)}
        except Exception as exc:
            return [], {"name": name, "kind": kind, "ok": False, "count": 0, "error": str(exc)[:120]}

    items, health = [], []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for got, row in pool.map(run, jobs):
            items += got
            health.append(row)
    for n, (name, url, kind, needs_au) in enumerate(GOOGLE):
        if n:
            sleep(2)
        got, row = run((name, url, kind, needs_au, True))
        items += got
        health.append(row)
    seen = set()
    for name, url in (("ransomware.live", CLAIMS_URL), ("ransomware.live AU", CLAIMS_AU_URL)):
        try:
            r = get(url, timeout=30)
            r.raise_for_status()
            got = [i for i in parse_claims(r.json()) if i["id"] not in seen]
            seen.update(i["id"] for i in got)
            items += got
            health.append({"name": name, "kind": "claim", "ok": True, "count": len(got)})
        except Exception as exc:
            health.append({"name": name, "kind": "claim", "ok": False, "count": 0, "error": str(exc)[:120]})
    return items, health
