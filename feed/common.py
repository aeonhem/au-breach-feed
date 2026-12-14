"""Shared HTTP helper, publisher list and Australian-context pattern."""
import re

import requests

UA = "au-breach-feed"

NEWS_FEEDS = [
    ("iTnews", "https://www.itnews.com.au/rss/rss.ashx"),
    ("ABC News", "https://www.abc.net.au/news/feed/2942460/rss.xml"),
    ("DataBreaches.net", "https://www.databreaches.net/feed/"),
    ("Infosecurity Magazine", "https://www.infosecurity-magazine.com/rss/news/"),
    ("Guardian Australia", "https://www.theguardian.com/australia-news/rss"),
    ("SBS News", "https://www.sbs.com.au/news/feed"),
    ("SmartCompany", "https://www.smartcompany.com.au/feed/"),
    ("The Conversation AU", "https://theconversation.com/au/articles.atom"),
    ("SMH Technology", "https://www.smh.com.au/rss/technology.xml"),
]

AU_CONTEXT = re.compile(
    r"\bAustralia|\bAustralian|\bAU\b|Sydney|Melbourne|Brisbane|Perth|Adelaide|Canberra|Hobart|Darwin|"
    r"\bNSW\b|Victoria\b|Queensland|\bOAIC\b|\bACSC\b|\bASD\b|Pty|\.au\b|Services Australia|Medibank|Optus|"
    r"Qantas|Telstra|Woolworths|Coles|council|TPG|Latitude|Western Sydney|ANU\b", re.I)


def http_get(url, **kw):
    headers = {"User-Agent": UA}
    headers.update(kw.pop("headers", {}))
    return requests.get(url, headers=headers, timeout=kw.pop("timeout", 60), **kw)
