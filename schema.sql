-- SocialPulse AI storage (SQLite). Created automatically by pipeline.py.
-- Raw collected data: posts and interactions. Derived data: scores, narratives, metrics.

CREATE TABLE IF NOT EXISTS posts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    platform      TEXT,                -- x, telegram, reddit, youtube ...
    user          TEXT,                -- account handle (hashed only in the dashboard export)
    text          TEXT,
    created_at    TEXT,                -- original post time, UTC, ISO format
    collected_at  TEXT,                -- when we stored it (timeline of collection)
    reply_to_user TEXT,
    location      TEXT,                -- public profile location text
    bio           TEXT,                -- public profile bio text
    UNIQUE (platform, user, text, created_at)
);
CREATE INDEX IF NOT EXISTS idx_posts_time ON posts (created_at);

CREATE TABLE IF NOT EXISTS interactions (   -- who replied to or mentioned whom
    post_id INTEGER,
    src     TEXT,
    dst     TEXT,
    type    TEXT,                           -- reply or mention
    ts      TEXT
);

CREATE TABLE IF NOT EXISTS scores (
    post_id   INTEGER PRIMARY KEY,
    sentiment REAL,                         -- -1 to +1 (sarcasm-adjusted)
    emotion   TEXT,                         -- raw model emotion
    stance    TEXT,                         -- Anxiety, Excitement, Support, Opposition, Sadness, Neutral
    sarcasm   INTEGER,                      -- 1 = flagged (low-confidence heuristic)
    lang      TEXT,
    segment   TEXT,
    narrative INTEGER
);

CREATE TABLE IF NOT EXISTS narratives (
    id INTEGER PRIMARY KEY, label TEXT, posts INTEGER, burst REAL, trend TEXT, first_seen TEXT
);

CREATE TABLE IF NOT EXISTS metrics (        -- narrative time series
    narrative INTEGER, bucket TEXT, volume INTEGER, mean_sentiment REAL
);
