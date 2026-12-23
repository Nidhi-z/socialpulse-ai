# SocialPulse AI — Narrative Flow

Free, open-source social media analytics. One idea ties everything together: the **narrative** (a topic cluster).
For each narrative you see mood over time (per group), audience, trend, and how it spreads between groups.

## Covers the problem statement
- **A. Collection + timeline:** X (dataset adapter), Telegram (live, Telethon), any CSV; stored in SQLite with timestamps.
- **B. Sentiment:** positive/neutral/negative plus Anxiety, Excitement, Support, Opposition, Sadness; rule-based sarcasm flag (low confidence); mood-flip detection.
- **C. Audience (aggregate only, small groups hidden):** language, region, age group (experimental), interests, professional background.
- **D. Trends:** rising narratives and rising keywords/hashtags, with evidence-cited "why trending".
- **E. Network:** replies/mentions graph, PageRank influencers, Louvain communities, spread playback, group-to-group flow.

## Run
```
pip install -r requirements.txt
python make_sample.py
python pipeline.py --synthetic --fast
# open docs/index.html
```
Real data and Telegram: see START_HERE.md.

## Layout
`pipeline.py` main code · `schema.sql` database · `telegram_fetch.py`, `live.py` live data · `evaluate.py` accuracy · `docs/` dashboard (GitHub Pages)

## Privacy
Public data only, hashed user IDs, aggregate stats, groups under 5 hidden.

## Limitations
Sarcasm/age/region are weak heuristics. Graph is reply/mention based. X data via recorded dataset (API is paid).
