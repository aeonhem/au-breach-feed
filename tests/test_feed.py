import json
from datetime import datetime, timedelta, timezone

import pytest

from feed import __main__ as feedmain
from feed import sources, tags, telemetry

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


class Resp:
    def __init__(self, content=b"", data=None, fail=False):
        self.content, self._data, self._fail = content, data, fail

    def raise_for_status(self):
        if self._fail:
            raise RuntimeError("HTTP 500")

    def json(self):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data


def rss(*entries):
    body = "".join(
        f"<item><title>{t}</title><link>{l}</link><pubDate>Mon, 14 Dec 2026 01:00:00 GMT</pubDate>"
        f"<description>{d}</description>{extra}</item>" for t, l, d, extra in entries)
    return f"<?xml version='1.0'?><rss version='2.0'><channel><title>x</title>{body}</channel></rss>".encode()


# ---- tags
def test_is_relevant_needs_au():
    assert tags.is_relevant("Ransomware hits hospital", needs_au=False)
    assert not tags.is_relevant("Ransomware hits hospital", needs_au=True)
    assert tags.is_relevant("Ransomware hits Sydney hospital", needs_au=True)
    assert not tags.is_relevant("Sydney weather today", needs_au=False)
    assert not tags.is_relevant("", needs_au=False) and not tags.is_relevant(None, needs_au=True)


def test_categories():
    assert tags.categories("nothing here", "news") == ["other"]
    assert "scam" in tags.categories("Phishing scam text", "news")
    assert tags.categories("Phishing scam", "claim")[0] == "ransomware"
    assert tags.categories("a ransomware gang", "claim").count("ransomware") == 1
    assert tags.categories("alert", "official") == ["official"]


def test_severity():
    assert tags.severity("Ransomware attack", ["ransomware"]) == "high"
    assert tags.severity("hacked site", ["attack"]) == "medium"
    assert tags.severity("an AI chatbot", ["ai"]) == "low"
    assert tags.severity("", ["other"]) == "low"


def test_states():
    assert tags.states("Brisbane and Perth hit") == ["QLD", "WA"]
    assert tags.states("Canberra agency") == ["ACT"]
    assert tags.states("no place") == ["National"]
    assert tags.states(None) == ["National"]


# ---- sources
def test_item_id_stable():
    assert sources.item_id("http://a") == sources.item_id(" http://a ")
    assert sources.item_id("http://a") != sources.item_id("http://b")
    assert len(sources.item_id("http://a")) == 12


def test_make_whole_item():
    it = sources.make("Ransomware hits Sydney firm", "http://a", "Src", "news", "2026-12-14T01:00:00Z")
    assert it == {"id": sources.item_id("http://a"), "title": "Ransomware hits Sydney firm", "url": "http://a",
                  "source": "Src", "kind": "news", "published": "2026-12-14T01:00:00Z",
                  "tags": ["ransomware"], "severity": "high", "states": ["NSW"], "reports": 1}


def test_parse_feed_relevance_and_au():
    c = rss(("Ransomware hits Sydney firm", "http://a", "", ""), ("Ransomware hits US firm", "http://b", "", ""),
            ("Cake recipe", "http://c", "", ""))
    assert [i["url"] for i in sources.parse_feed(c, "S", "news", True)] == ["http://a"]
    assert [i["url"] for i in sources.parse_feed(c, "S", "news", False)] == ["http://a", "http://b"]


def test_parse_feed_skips_incomplete_entries():
    c = b"<rss version='2.0'><channel><item><title>Ransomware</title><link>http://a</link></item></channel></rss>"
    assert sources.parse_feed(c, "S", "news", False) == []  # no date


def test_parse_feed_video_title_only():
    c = rss(("Cake show", "http://v1", "ransomware hacked cyber", ""), ("Hackers hit bank", "http://v2", "", ""))
    assert [i["url"] for i in sources.parse_feed(c, "Chan", "video", False)] == ["http://v2"]
    # a news feed would have kept the first one through its summary
    assert len(sources.parse_feed(c, "Chan", "news", False)) == 2


def test_parse_feed_official_always_kept():
    c = rss(("Weekly notes", "http://o", "nothing", ""))
    out = sources.parse_feed(c, "ACSC", "official", False)
    assert len(out) == 1 and "official" in out[0]["tags"] and out[0]["severity"] == "medium"


def test_parse_feed_google_news_split():
    c = rss(("Hackers hit Sydney bank - ABC News", "http://g", "", "<source url='http://abc'>ABC News</source>"))
    it = sources.parse_feed(c, "Google News 1", "news", True, split_publisher=True)[0]
    assert it["title"] == "Hackers hit Sydney bank" and it["source"] == "ABC News"
    it = sources.parse_feed(c, "Google News 1", "news", True, split_publisher=False)[0]
    assert it["title"].endswith(" - ABC News") and it["source"] == "Google News 1"


def test_parse_feed_split_without_matching_suffix():
    c = rss(("Hackers hit Sydney bank", "http://g", "", "<source url='http://abc'>ABC News</source>"))
    it = sources.parse_feed(c, "G", "news", True, split_publisher=True)[0]
    assert it["title"] == "Hackers hit Sydney bank" and it["source"] == "ABC News"


def test_parse_feed_atom():
    c = (b"<feed xmlns='http://www.w3.org/2005/Atom'><entry><title>Ransomware attack</title>"
         b"<link href='http://at'/><updated>2026-12-14T01:00:00Z</updated></entry></feed>")
    out = sources.parse_feed(c, "A", "official", False)
    assert out[0]["published"] == "2026-12-14T01:00:00Z" and out[0]["url"] == "http://at"


def test_parse_claims_au_only_high():
    rows = [{"country": "AU", "victim": "Acme", "group": "lockbit", "discovered": "2026-12-14 01:02:03.5"},
            {"country": "au", "post_title": "Beta", "group": "g", "attackdate": "2026-12-13"},
            {"country": "US", "victim": "Foo", "group": "g", "discovered": "2026-12-14 01:00:00"},
            {"victim": "NoCountry", "group": "g", "discovered": "2026-12-14 01:00:00"},
            {"country": "AU", "victim": "", "group": "g", "discovered": "2026-12-14 01:00:00"},
            {"country": "AU", "victim": "NoGroup", "group": "", "discovered": "2026-12-14 01:00:00"},
            {"country": "AU", "victim": "NoDate", "group": "g"}]
    out = sources.parse_claims(rows)
    assert [i["title"] for i in out] == ["lockbit claims to have hit Acme", "g claims to have hit Beta"]
    assert all(i["severity"] == "high" and i["kind"] == "claim" and i["tags"][0] == "ransomware" for i in out)
    assert out[0]["published"] == "2026-12-14T01:02:03Z"
    assert out[0]["url"] == "https://www.ransomware.live/group/lockbit#Acme"
    assert sources.parse_claims(None) == []


def make_get(calls, fail=(), claims=None):
    feed = rss(("Ransomware hits Sydney firm", "http://a", "", ""))

    def get(url, timeout=0):
        calls.append(url)
        if any(f in url for f in fail):
            raise RuntimeError("boom")
        if "ransomware.live" in url:
            return Resp(data=claims if claims is not None else [])
        return Resp(feed)
    return get


def test_fetch_all_sleeps_between_google_queries_and_runs_all():
    calls, naps = [], []
    items, health = sources.fetch_all(get=make_get(calls), sleep=naps.append)
    assert naps == [2, 2, 2, 2]  # five Google requests (4 queries + ACSC), a pause before each after the first
    assert sum("news.google.com" in u for u in calls) == 5
    names = [h["name"] for h in health]
    assert names[-7:] == ["Google News 1", "Google News 2", "Google News 3", "Google News 4", "ACSC",
                          "ransomware.live", "ransomware.live AU"]
    assert len(health) == len(sources.PUBLISHERS) + len(sources.VIDEO) + 7
    assert sum(sources.CLAIMS_URL == u for u in calls) == 1 and sum(sources.CLAIMS_AU_URL == u for u in calls) == 1
    assert all(h["ok"] for h in health) and items


def test_fetch_all_one_failure_does_not_stop_others():
    calls, naps = [], []
    _, health = sources.fetch_all(get=make_get(calls, fail=("crikey", "news.google.com/rss/search?q=%28cyber")),
                                  sleep=naps.append)
    bad = {h["name"]: h for h in health if not h["ok"]}
    assert set(bad) == {"Crikey", "Google News 1"}
    assert bad["Crikey"]["count"] == 0 and "boom" in bad["Crikey"]["error"]
    assert sum(h["ok"] for h in health) == len(health) - 2
    assert naps == [2, 2, 2, 2]  # later queries still ran


def test_fetch_all_claims_failure_and_http_error():
    def get(url, timeout=0):
        if "ransomware.live" in url:
            return Resp(fail=True)
        return Resp(rss())
    _, health = sources.fetch_all(get=get, sleep=lambda s: None)
    rows = health[-2:]
    assert [r["name"] for r in rows] == ["ransomware.live", "ransomware.live AU"]
    for row in rows:
        assert row["ok"] is False and row["count"] == 0 and "HTTP 500" in row["error"]
    assert all(h["ok"] for h in health[:-2])


def test_fetch_all_claims_items():
    claims = [{"country": "AU", "victim": "Acme", "group": "g", "discovered": "2026-12-14 01:00:00"},
              {"country": "US", "victim": "Z", "group": "g", "discovered": "2026-12-14 01:00:00"}]
    items, health = sources.fetch_all(get=make_get([], claims=claims), sleep=lambda s: None)
    got = [i for i in items if i["kind"] == "claim"]
    # both claim URLs return the same row: it is counted once, by the first URL
    assert len(got) == 1 and health[-2]["count"] == 1 and health[-1]["count"] == 0
    assert health[-2]["ok"] and health[-1]["ok"]


# ---- telemetry
def test_parse_kev():
    data = {"vulnerabilities": [
        {"cveID": "CVE-1", "vendorProject": "A", "product": "p", "vulnerabilityName": "n",
         "dateAdded": "2026-12-10", "knownRansomwareCampaignUse": "Known"},
        {"cveID": "CVE-2", "vendorProject": "A", "dateAdded": "2026-10-01", "knownRansomwareCampaignUse": "Unknown"},
        {"cveID": "CVE-3", "vendorProject": "B", "dateAdded": "2026-01-01"}]}
    out = telemetry.parse_kev(data, NOW)
    assert out["added_90d"] == 2 and out["vendors_90d"] == [("A", 2)]
    assert [v["cve"] for v in out["latest"]] == ["CVE-1", "CVE-2", "CVE-3"]
    assert out["latest"][0]["ransomware"] is True and out["latest"][1]["ransomware"] is False
    assert telemetry.parse_kev({}, NOW) == {"vendors_90d": [], "added_90d": 0, "latest": []}


def test_parse_nvd():
    def cve(i, score, pub, key="cvssMetricV31"):
        return {"cve": {"id": i, "published": pub + "T00:00:00", "metrics": {key: [{"cvssData": {"baseScore": score}}]},
                        "descriptions": [{"lang": "es", "value": "hola"}, {"lang": "en", "value": "x" * 300}]}}
    data = {"totalResults": 99, "vulnerabilities": [cve("A", 9.0, "2026-12-01"), cve("B", 10.0, "2026-11-30"),
                                                    cve("C", 9.0, "2026-12-05", "cvssMetricV40"), {"cve": {"id": "D"}}]}
    out = telemetry.parse_nvd(data)
    assert out["count_7d"] == 99
    assert [r["cve"] for r in out["top"]] == ["B", "C", "A", "D"]
    assert len(out["top"][0]["summary"]) == 180 and out["top"][3]["score"] is None
    assert telemetry.parse_nvd({}) == {"count_7d": 0, "top": []}


def test_parse_feodo():
    rows = [{"country": "US", "malware": "Emotet", "port": 443, "first_seen": "2026-12-01 10:00:00", "status": "online"},
            {"country": "US", "malware": "QakBot", "port": 80, "first_seen": "2026-12-05 10:00:00", "status": "online"},
            {"malware": "Emotet"}]
    out = telemetry.parse_feodo(rows)
    assert out["servers"] == 3 and out["by_country"][0] == ("US", 2) and ("?", 1) in out["by_country"]
    assert out["by_malware"][0] == ("Emotet", 2)
    assert out["newest"][0]["first_seen"] == "2026-12-05" and out["newest"][0]["malware"] == "QakBot"
    assert telemetry.parse_feodo(None)["servers"] == 0


def test_parse_isc():
    data = {"0": {"rank": 2, "targetport": 22, "records": 5}, "1": {"rank": 1, "targetport": 445, "records": 9},
            "meta": {"rank": 0}}
    assert telemetry.parse_isc(data) == {"ports": [{"port": 445, "records": 9}, {"port": 22, "records": 5}]}
    assert telemetry.parse_isc(None) == {"ports": []}


def tele_get(calls, fail=()):
    def get(url, timeout=0):
        calls.append(url)
        if any(f in url for f in fail):
            raise RuntimeError("down")
        if "cisa" in url:
            return Resp(data={"vulnerabilities": []})
        if "nvd" in url:
            return Resp(data={"vulnerabilities": []})
        if "feodo" in url:
            return Resp(data=[])
        return Resp(data={})
    return get


def test_telemetry_fetch_fresh_install():
    calls = []
    out, health = telemetry.fetch(None, NOW, tele_get(calls))
    assert set(out) == {"kev", "nvd", "feodo", "isc"} and len(calls) == 4
    assert all(b["fetched_utc"] == "2026-12-14T12:00:00Z" for b in out.values())
    assert all(h["ok"] and h["kind"] == "telemetry" for h in health)
    assert "pubStartDate=2026-12-07T00:00:00.000" in [c for c in calls if "nvd" in c][0]


def test_telemetry_keeps_recent_blocks_without_fetching():
    old = {"fetched_utc": (NOW - timedelta(minutes=54)).strftime("%Y-%m-%dT%H:%M:%SZ"), "marker": 1}
    calls = []
    out, health = telemetry.fetch({"kev": old}, NOW, tele_get(calls))
    assert out["kev"] is old and not any("cisa" in c for c in calls) and len(calls) == 3
    assert health[0] == {"name": "kev", "kind": "telemetry", "ok": True, "count": None, "cached": True}


def test_telemetry_refetches_at_55_minutes():
    old = {"fetched_utc": (NOW - timedelta(minutes=55)).strftime("%Y-%m-%dT%H:%M:%SZ"), "marker": 1}
    calls = []
    out, _ = telemetry.fetch({"kev": old}, NOW, tele_get(calls))
    assert any("cisa" in c for c in calls) and "marker" not in out["kev"]


def test_telemetry_keeps_old_block_on_failure():
    old = {"fetched_utc": (NOW - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"), "marker": 1}
    out, health = telemetry.fetch({"kev": old}, NOW, tele_get([], fail=("cisa", "feodo")))
    assert out["kev"] is old and "feodo" not in out and set(out) == {"kev", "nvd", "isc"}
    bad = {h["name"]: h for h in health if not h["ok"]}
    assert set(bad) == {"kev", "feodo"} and "down" in bad["kev"]["error"] and bad["kev"]["count"] == 0


def test_telemetry_bad_json_is_failure():
    def get(url, timeout=0):
        return Resp(data=ValueError("not json"))
    out, health = telemetry.fetch(None, NOW, get)
    assert out == {} and not any(h["ok"] for h in health)


# ---- merge
def it(i, title, published, source="S", url=None):
    return {"id": i, "title": title, "url": url or f"http://{i}", "source": source, "published": published, "reports": 1}


def test_merge_window_and_order():
    prev = [it("old", "Old story", "2026-11-01T00:00:00Z"), it("edge", "Edge", "2026-11-14T12:00:00Z"),
            it("a", "Story A", "2026-12-10T00:00:00Z")]
    new = [it("b", "Story B", "2026-12-13T00:00:00Z"), it("fut", "Far future", "2026-12-20T00:00:00Z"),
           it("soon", "Tomorrow", "2026-12-15T11:00:00Z"), {"id": "nodate", "title": "x", "url": "u", "source": "s"}]
    out = feedmain.merge(prev, new, NOW)
    assert [i["id"] for i in out] == ["soon", "b", "a", "edge"]  # newest first; 30 days inclusive; <= now+1 day


def test_merge_duplicate_id_skipped():
    out = feedmain.merge([it("a", "Same", "2026-12-10T00:00:00Z")], [it("a", "Same", "2026-12-10T00:00:00Z", source="Z")], NOW)
    assert len(out) == 1 and "also" not in out[0] and out[0]["reports"] == 1


def test_merge_same_headline_adds_also():
    prev = [it("a", "Optus: hacked!", "2026-12-10T00:00:00Z", "ABC")]
    new = [it("b", "optus hacked", "2026-12-11T00:00:00Z", "SBS"), it("c", "Optus - Hacked", "2026-12-11T01:00:00Z", "9News")]
    out = feedmain.merge(prev, new, NOW)
    assert len(out) == 1 and out[0]["id"] == "a" and out[0]["reports"] == 3
    assert out[0]["also"] == [{"source": "SBS", "url": "http://b"}, {"source": "9News", "url": "http://c"}]


def test_merge_also_capped_and_no_input_mutation():
    prev = [it("a", "Big", "2026-12-10T00:00:00Z")]
    new = [it(f"n{k}", "Big", "2026-12-11T00:00:00Z") for k in range(12)]
    out = feedmain.merge(prev, new, NOW)
    assert len(out[0]["also"]) == 8 and out[0]["reports"] == 9
    assert "also" not in prev[0]
    assert feedmain.merge([], [], NOW) == []


def test_merge_empty_title_not_merged():
    out = feedmain.merge([], [it("a", "", "2026-12-10T00:00:00Z"), it("b", "!!!", "2026-12-10T00:00:00Z")], NOW)
    assert {i["id"] for i in out} == {"a", "b"}  # blank headlines are never merged


def test_title_key():
    assert feedmain.title_key("Optus: Hacked!") == "optushacked"
    assert feedmain.title_key(None) == ""
    assert len(feedmain.title_key("a" * 200)) == 80


# ---- load_previous
def test_load_previous_bad_local_json_non_dict_live_exits(tmp_path, monkeypatch):
    monkeypatch.setattr(feedmain, "OUT_DIR", tmp_path)
    (tmp_path / "feed.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(SystemExit):
        feedmain.load_previous(lambda u, timeout=0: Resp(data=["not a dict"]))


def test_load_previous_bad_json_everywhere(tmp_path, monkeypatch):
    monkeypatch.setattr(feedmain, "OUT_DIR", tmp_path)

    def get(url, timeout=0):
        raise RuntimeError("offline")
    with pytest.raises(SystemExit):
        feedmain.load_previous(get)
    with pytest.raises(SystemExit):
        feedmain.load_previous(lambda u, timeout=0: Resp(data=ValueError("bad")))
    with pytest.raises(SystemExit):
        feedmain.load_previous(lambda u, timeout=0: Resp(fail=True))  # HTTP 500 is not a fresh start


def test_load_previous_local_and_live(tmp_path, monkeypatch):
    monkeypatch.setattr(feedmain, "OUT_DIR", tmp_path)
    assert feedmain.load_previous(lambda u, timeout=0: Resp(data={"items": [1]})) == {"items": [1]}
    (tmp_path / "feed.json").write_text('{"items": [2]}', encoding="utf-8")

    def get(url, timeout=0):
        raise AssertionError("must not hit the network when the local file is good")
    assert feedmain.load_previous(get) == {"items": [2]}



def test_acsc_via_google_news_keeps_all_and_labels_acsc():
    c = (b"<?xml version='1.0'?><rss version='2.0'><channel><title>x</title><item>"
         b"<title>Critical vulnerability in Example - Cyber.gov.au</title><link>http://g/1</link>"
         b"<pubDate>Mon, 14 Dec 2026 01:00:00 GMT</pubDate><source url='https://www.cyber.gov.au'>Cyber.gov.au</source>"
         b"</item></channel></rss>")
    it = sources.parse_feed(c, "ACSC", "official", False, split_publisher=True)[0]
    assert it["title"] == "Critical vulnerability in Example" and it["source"] == "ACSC"
    assert it["kind"] == "official" and "official" in it["tags"]
    assert "site%3Acyber.gov.au" in sources.ACSC_URL or "site:cyber.gov.au" in sources.ACSC_URL


def test_every_source_tries_once():
    calls = []

    def get(url, timeout=0):
        calls.append(url)
        raise RuntimeError("down")
    _, health = sources.fetch_all(get=get, sleep=lambda s: None)
    assert len(calls) == len(set(calls)) == len(health)
    assert not any(h["ok"] for h in health)


# ---- new behaviour (live fetch, claims, AU context)
class Resp404(Resp):
    status_code = 404

    def raise_for_status(self):
        raise RuntimeError("HTTP 404")


def test_load_previous_live_url_has_cache_buster(tmp_path, monkeypatch):
    monkeypatch.setattr(feedmain, "OUT_DIR", tmp_path)
    seen = []

    def get(url, timeout=0):
        seen.append(url)
        return Resp(data={"items": []})
    feedmain.load_previous(get)
    base, _, q = seen[0].partition("?t=")
    assert base == feedmain.LIVE_URL and q.isdigit()
    assert abs(int(q) - int(__import__("time").time())) < 60


def test_load_previous_404_starts_fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(feedmain, "OUT_DIR", tmp_path)
    assert feedmain.load_previous(lambda u, timeout=0: Resp404()) == {}


def test_load_previous_status_200_and_missing_status_ok(tmp_path, monkeypatch):
    monkeypatch.setattr(feedmain, "OUT_DIR", tmp_path)

    class R200(Resp):
        status_code = 200
    assert feedmain.load_previous(lambda u, timeout=0: R200(data={"a": 1})) == {"a": 1}
    assert feedmain.load_previous(lambda u, timeout=0: Resp(data={"b": 2})) == {"b": 2}  # no status_code


def test_load_previous_other_status_exits(tmp_path, monkeypatch):
    monkeypatch.setattr(feedmain, "OUT_DIR", tmp_path)

    class R503(Resp):
        status_code = 503

        def raise_for_status(self):
            raise RuntimeError("HTTP 503")
    with pytest.raises(SystemExit) as e:
        feedmain.load_previous(lambda u, timeout=0: R503())
    assert "not deploying" in str(e.value)


def test_load_previous_local_wins_without_fetch(tmp_path, monkeypatch):
    monkeypatch.setattr(feedmain, "OUT_DIR", tmp_path)
    (tmp_path / "feed.json").write_text('{"items": [3]}', encoding="utf-8")

    def get(url, timeout=0):
        raise AssertionError("no fetch expected")
    assert feedmain.load_previous(get) == {"items": [3]}


def test_gnews_queries_shape():
    assert len(sources.GNEWS_QUERIES) == 4
    assert [au for _, au in sources.GNEWS_QUERIES] == [False, False, False, True]
    assert "cyberdaily" in sources.GNEWS_QUERIES[3][0]
    google = [g for g in sources.GOOGLE if g[0].startswith("Google News")]
    assert [g[3] for g in google] == [False, False, False, True]


CLAIM_NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def test_parse_claims_countryvictims_shape():
    rows = [{"post_title": "Acme Pty Ltd", "group_name": "akira", "country": "AU",
             "discovered": "2026-12-14T08:20:35.812571+00:00"}]
    out = sources.parse_claims(rows, now=CLAIM_NOW)
    assert len(out) == 1
    assert out[0]["title"] == "akira claims to have hit Acme Pty Ltd"
    assert out[0]["published"] == "2026-12-14T08:20:35Z"
    assert out[0]["url"] == "https://www.ransomware.live/group/akira#Acme+Pty+Ltd"
    assert out[0]["kind"] == "claim" and out[0]["severity"] == "high"


def test_parse_claims_drops_old_rows_keeps_boundary():
    rows = [{"country": "AU", "victim": "Old", "group": "g", "discovered": "2026-11-13 11:59:59"},
            {"country": "AU", "victim": "Edge", "group": "g", "discovered": "2026-11-14 12:00:00"},
            {"country": "AU", "victim": "New", "group": "g", "discovered": "2026-12-13 12:00:00"}]
    out = sources.parse_claims(rows, now=CLAIM_NOW)
    assert [i["title"] for i in out] == ["g claims to have hit Edge", "g claims to have hit New"]
    assert sources.CLAIMS_DAYS == 30


def test_parse_claims_au_website_with_empty_country():
    rows = [{"country": "", "victim": "Acme", "group": "g", "website": "acme.com.au", "discovered": "2026-12-14 01:00:00"},
            {"victim": "Beta", "group": "g", "domain": "BETA.org.au/", "discovered": "2026-12-14 01:00:00"},
            {"country": None, "victim": "Gamma", "group": "g", "website": "gamma.com", "discovered": "2026-12-14 01:00:00"},
            {"country": "US", "victim": "Delta", "group": "g", "website": "delta.com.au", "discovered": "2026-12-14 01:00:00"},
            {"victim": "Epsilon", "group": "g", "discovered": "2026-12-14 01:00:00"}]
    out = sources.parse_claims(rows, now=CLAIM_NOW)
    assert [i["title"] for i in out] == ["g claims to have hit Acme", "g claims to have hit Beta"]


def test_fetch_all_dedupes_claims_across_two_urls():
    row = {"country": "AU", "victim": "Acme", "group": "g", "discovered": "2026-12-14 01:00:00"}
    other = {"post_title": "Other", "group_name": "h", "country": "AU", "discovered": "2026-12-14 02:00:00"}

    def get(url, timeout=0):
        if url == sources.CLAIMS_URL:
            return Resp(data=[row])
        if url == sources.CLAIMS_AU_URL:
            return Resp(data=[row, other])
        return Resp(rss())
    items, health = sources.fetch_all(get=get, sleep=lambda s: None)
    got = [i for i in items if i["kind"] == "claim"]
    assert sorted(i["title"] for i in got) == ["g claims to have hit Acme", "h claims to have hit Other"]
    assert len({i["id"] for i in got}) == 2
    assert (health[-2]["count"], health[-1]["count"]) == (1, 1)


def test_fetch_all_one_claim_url_fails_other_still_used():
    row = {"country": "AU", "victim": "Acme", "group": "g", "discovered": "2026-12-14 01:00:00"}

    def get(url, timeout=0):
        if url == sources.CLAIMS_URL:
            raise RuntimeError("down")
        if url == sources.CLAIMS_AU_URL:
            return Resp(data=[row])
        return Resp(rss())
    items, health = sources.fetch_all(get=get, sleep=lambda s: None)
    assert health[-2]["ok"] is False and "down" in health[-2]["error"]
    assert health[-1]["ok"] is True and health[-1]["count"] == 1
    assert len([i for i in items if i["kind"] == "claim"]) == 1


@pytest.mark.parametrize("text", [
    "QLD council hit by ransomware", "Ransomware attack on Qld hospital", "Vic government data breach",
    "Hackers hit WA health", "SA Health ransomware", "TAS ransomware attack", "ACT Government hacked",
    "NT hospital data breach", "ATO phishing scam alert", "AFP warns of scam", "NAB customers hit by scam",
    "ANZ data breach", "ASX hacked", "NDIS provider ransomware", "Ransomware hits Gold Coast clinic",
    "Medicare data leak", "Westpac scam alert", "Tasmania ransomware", "Centrelink phishing",
])
def test_au_context_matches_new_terms(text):
    assert tags.is_relevant(text, needs_au=True), text


@pytest.mark.parametrize("text", [
    "hackers act fast", "Ransomware gang will act soon", "Hackers sa", "ransomware in the nt of it",
    "ransomware vic", "hackers wa", "ransomware tas", "ransomware qld", "ransomware ato", "hackers nab data",
    "Hackers anz", "hackers asx", "hackers ndis", "hackers afp", "Hackers ACTION", "Ransomware SAFE",
])
def test_au_context_ignores_lowercase_short_words(text):
    assert not tags.is_relevant(text, needs_au=True), text
    assert tags.is_relevant(text, needs_au=False)
