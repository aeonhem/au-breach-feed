"""`python -m feed`: refresh out/feed.json.

The previous feed comes from out/feed.json when present (local runs), else from the live copy,
so the 15-minute job needs no git commits.
"""
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .common import http_get
from . import sources, telemetry

OUT_DIR = Path(__file__).resolve().parent.parent / "out"
LIVE_URL = os.environ.get("FEED_PREV_URL", "https://au-breach-feed.pages.dev/feed.json")
KEEP_DAYS = 30
MAX_ITEMS = 2000
# Any page may read the feed: it holds only public headlines and links.
HEADERS = """/feed.json
  Access-Control-Allow-Origin: *
  Cache-Control: public, max-age=300
"""
log = logging.getLogger("feed")


def load_previous(get=http_get):
    local = OUT_DIR / "feed.json"
    if local.exists():
        try:
            return json.loads(local.read_text(encoding="utf-8"))
        except ValueError:
            pass
    try:
        # The live copy is cached for 5 minutes; a fresh query string skips the cache.
        r = get(f"{LIVE_URL}?t={int(time.time())}", timeout=30)
        if getattr(r, "status_code", 200) == 404:
            log.warning("feed: no live feed yet; starting fresh")
            return {}
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict):
            raise ValueError("live feed is not a JSON object")
        return data
    except Exception as exc:
        # Never deploy over 30 days of history because one fetch failed.
        raise SystemExit(f"feed: could not read the live feed ({exc}); not deploying")


def title_key(title):
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())[:80]


def merge(previous, new, now):
    """Old items first so first-seen order holds. Same id = same item. Same headline elsewhere = one more report."""
    lo = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hi = (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    by_id, by_title, out = set(), {}, []
    for it in list(previous) + list(new):
        if not (lo <= (it.get("published") or "") <= hi) or it["id"] in by_id:
            continue
        by_id.add(it["id"])
        key = title_key(it["title"])
        first = by_title.get(key)
        if first is not None and key:
            also = first.setdefault("also", [])
            if len(also) < 8 and all(a["url"] != it["url"] for a in also):
                also.append({"source": it["source"], "url": it["url"]})
            first["reports"] = 1 + len(also)
            continue
        it = dict(it)
        by_title[key] = it
        out.append(it)
    out.sort(key=lambda i: i["published"], reverse=True)
    return out[:MAX_ITEMS]


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    now = datetime.now(timezone.utc)
    prev = load_previous()
    new, health = sources.fetch_all()
    tele, tele_health = telemetry.fetch(prev.get("telemetry"), now)
    items = merge(prev.get("items") or [], new, now)
    feed = {"generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "items": items,
            "telemetry": tele, "health": health + tele_health}
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "feed.json").write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
    (OUT_DIR / "_headers").write_text(HEADERS, encoding="utf-8")
    bad = [h["name"] for h in feed["health"] if not h["ok"]]
    log.info("feed: %d new fetched, %d kept; failed: %s", len(new), len(items), bad or "none")
    for h in feed["health"]:
        if not h["ok"]:
            log.warning("feed: %s failed: %s", h["name"], h.get("error", "?"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
