"""Open threat telemetry: CISA KEV, NVD critical flaws, abuse.ch Feodo Tracker, SANS ISC top ports.

Global data, not Australia only. Refreshed at most once an hour; the stored block is kept otherwise.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone

from .common import http_get

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NVD_URL = ("https://services.nvd.nist.gov/rest/json/cves/2.0?cvssV3Severity=CRITICAL"
           "&pubStartDate={start}&pubEndDate={end}")
FEODO_URL = "https://feodotracker.abuse.ch/downloads/ipblocklist.json"
ISC_URL = "https://isc.sans.edu/api/topports/records/10?json"
MAX_AGE = timedelta(minutes=55)


def parse_kev(data, today):
    vulns = data.get("vulnerabilities") or []
    since = (today - timedelta(days=90)).strftime("%Y-%m-%d")
    recent = [v for v in vulns if (v.get("dateAdded") or "") >= since]
    latest = sorted(vulns, key=lambda v: v.get("dateAdded") or "", reverse=True)[:8]
    return {
        "vendors_90d": Counter(v.get("vendorProject") or "?" for v in recent).most_common(10),
        "added_90d": len(recent),
        "latest": [{"cve": v.get("cveID"), "vendor": v.get("vendorProject"), "product": v.get("product"),
                    "name": v.get("vulnerabilityName"), "added": v.get("dateAdded"),
                    "ransomware": v.get("knownRansomwareCampaignUse") == "Known"} for v in latest],
    }


def _score(cve):
    for key in ("cvssMetricV31", "cvssMetricV40", "cvssMetricV30"):
        for m in (cve.get("metrics") or {}).get(key) or []:
            s = (m.get("cvssData") or {}).get("baseScore")
            if s is not None:
                return s
    return None


def parse_nvd(data):
    rows = []
    for v in data.get("vulnerabilities") or []:
        c = v.get("cve") or {}
        desc = next((d.get("value") for d in c.get("descriptions") or [] if d.get("lang") == "en"), "")
        rows.append({"cve": c.get("id"), "score": _score(c), "published": (c.get("published") or "")[:10],
                     "summary": (desc or "")[:180]})
    rows.sort(key=lambda r: (r["score"] or 0, r["published"]), reverse=True)
    return {"count_7d": data.get("totalResults", len(rows)), "top": rows[:10]}


def parse_feodo(rows):
    rows = rows or []
    return {
        "servers": len(rows),
        "by_country": Counter(r.get("country") or "?" for r in rows).most_common(10),
        "by_malware": Counter(r.get("malware") or "?" for r in rows).most_common(8),
        "newest": [{"malware": r.get("malware"), "country": r.get("country"), "port": r.get("port"),
                    "first_seen": (r.get("first_seen") or "")[:10], "status": r.get("status")}
                   for r in sorted(rows, key=lambda r: r.get("first_seen") or "", reverse=True)[:6]],
    }


def parse_isc(data):
    rows = [v for k, v in (data or {}).items() if k.isdigit() and isinstance(v, dict)]
    rows.sort(key=lambda r: r.get("rank") or 99)
    return {"ports": [{"port": r.get("targetport"), "records": r.get("records")} for r in rows[:10]]}


def fetch(previous, now=None, get=http_get):
    """Return (telemetry, health). Blocks fetched under an hour ago are kept as they are."""
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    start = (now - timedelta(days=7)).strftime("%Y-%m-%dT00:00:00.000")
    end = now.strftime("%Y-%m-%dT%H:%M:%S.000")
    jobs = {
        "kev": (KEV_URL, lambda r: parse_kev(r.json(), now)),
        "nvd": (NVD_URL.format(start=start, end=end), lambda r: parse_nvd(r.json())),
        "feodo": (FEODO_URL, lambda r: parse_feodo(r.json())),
        "isc": (ISC_URL, lambda r: parse_isc(r.json())),
    }
    out, health = {}, []
    for key, (url, parse) in jobs.items():
        old = (previous or {}).get(key)
        fresh = old and old.get("fetched_utc") and now - datetime.strptime(
            old["fetched_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) < MAX_AGE
        if fresh:
            out[key] = old
            health.append({"name": key, "kind": "telemetry", "ok": True, "count": None, "cached": True})
            continue
        try:
            r = get(url, timeout=45)
            r.raise_for_status()
            out[key] = dict(parse(r), fetched_utc=stamp)
            health.append({"name": key, "kind": "telemetry", "ok": True, "count": None})
        except Exception as exc:
            if old:
                out[key] = old
            health.append({"name": key, "kind": "telemetry", "ok": False, "count": 0, "error": str(exc)[:120]})
    return out, health
