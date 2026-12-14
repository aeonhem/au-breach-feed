"""Keyword rules for the live feed: relevance, categories, severity and state.

All automatic and simple on purpose. The page says the tags can be wrong.
"""
import re

from .common import AU_CONTEXT

CYBER = re.compile(
    r"cyber|hack(?:ed|ers?|ing)?\b|data breach|breach(?:ed|es)?\b|ransomware|malware|phishing|scam|"
    r"data leak|leaked|stolen data|data theft|extortion|ddos|denial of service|vulnerabilit|zero-day|"
    r"CVE-\d{4}|unauthori[sz]ed access|identity theft|spyware|infostealer|botnet", re.I)

CATEGORIES = [
    ("ransomware", re.compile(r"ransom|extortion|leak site", re.I)),
    ("breach", re.compile(r"breach|leak(?:ed)?\b|stolen data|data theft|exposed|personal information|"
                          r"customer data|records", re.I)),
    ("attack", re.compile(r"cyber ?-?attack|hack(?:ed|ers?|ing)?\b|intrusion|cyber incident|ddos|"
                          r"denial of service|unauthori[sz]ed access|compromis", re.I)),
    ("scam", re.compile(r"scam|phishing|smishing|fraud|impersonat|fake (?:text|email|call)", re.I)),
    ("vulnerability", re.compile(r"vulnerabilit|CVE-\d{4}|zero-day|0-day|patch(?:es|ed)?\b|exploit", re.I)),
    ("ai", re.compile(r"\bAI\b|artificial intelligence|deepfake|\bLLM|chatbot|voice clon|generative", re.I)),
    ("outage", re.compile(r"outage|offline|went down|systems down|disrupt", re.I)),
]

HIGH = re.compile(
    r"ransom|critical|nationwide|millions?\b|shut ?down|emergency|zero-day|state-sponsored|"
    r"nation-state|crippl|halt|medical records|health records", re.I)

STATES = [
    ("NSW", re.compile(r"\bNSW\b|New South Wales|Sydney|Newcastle|Wollongong", re.I)),
    ("VIC", re.compile(r"\bVic\b|Victoria(?:n)?\b|Melbourne|Geelong|Ballarat", re.I)),
    ("QLD", re.compile(r"\bQld\b|Queensland|Brisbane|Gold Coast|Townsville|Cairns", re.I)),
    ("WA", re.compile(r"Western Australia|Perth\b", re.I)),
    ("SA", re.compile(r"South Australia|Adelaide", re.I)),
    ("TAS", re.compile(r"Tasmania|Hobart|Launceston", re.I)),
    ("ACT", re.compile(r"Canberra|\bACT (?:Government|Health|Policing)", re.I)),
    ("NT", re.compile(r"Northern Territory|Darwin\b", re.I)),
]


def is_relevant(text, needs_au):
    """Cyber words always; Australian context too for international publishers."""
    if not CYBER.search(text or ""):
        return False
    return bool(AU_CONTEXT.search(text)) if needs_au else True


def categories(text, kind):
    tags = [name for name, rx in CATEGORIES if rx.search(text or "")]
    if kind == "claim" and "ransomware" not in tags:
        tags.insert(0, "ransomware")
    if kind == "official":
        tags.append("official")
    return tags or ["other"]


def severity(text, tags):
    if HIGH.search(text or ""):
        return "high"
    if {"ransomware", "breach", "attack", "scam", "vulnerability", "official"} & set(tags):
        return "medium"
    return "low"


def states(text):
    found = [code for code, rx in STATES if rx.search(text or "")]
    return found or ["National"]
