# AU breach feed

A live feed of Australian cyber-security news, Australian Cyber Security Centre alerts (found through Google News),
and ransomware leak-site claims that name Australian organisations. A GitHub Actions job refreshes it
every 15 minutes and publishes `feed.json` to https://au-breach-feed.pages.dev/feed.json.
The AU breach tracker site (https://au-breach-tracker.pages.dev/) reads this file.

## What it stores
- For each item: the headline, the link, the publisher, the date, and tags made from the headline.
- No article text. No personal data.
- Hourly global threat counts from CISA KEV, NVD, abuse.ch Feodo Tracker and SANS ISC.

## Caveats
- Leak-site claims are unverified. A claim is not proof of a breach.
- Counts are publicly reported items only.

## Run locally
```
pip install -r requirements.txt
python -m pytest -q
python -m feed        # writes out/feed.json
```
