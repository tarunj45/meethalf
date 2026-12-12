CREATE TABLE IF NOT EXISTS calendar_feeds (
    identity TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE
);
