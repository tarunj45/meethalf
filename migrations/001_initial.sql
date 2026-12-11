CREATE TABLE IF NOT EXISTS rooms (
    id TEXT PRIMARY KEY,
    invite_hash TEXT UNIQUE NOT NULL,
    expires BIGINT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS room_expiry_idx ON rooms(expires);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    google_sub TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    identity TEXT NOT NULL,
    scope TEXT REFERENCES rooms(id) ON DELETE CASCADE,
    expires BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS session_expiry_idx ON sessions(expires);
CREATE TABLE IF NOT EXISTS otp (
    email TEXT PRIMARY KEY,
    digest TEXT NOT NULL,
    issued BIGINT NOT NULL,
    attempts INTEGER NOT NULL CHECK (attempts BETWEEN 0 AND 5)
);
CREATE TABLE IF NOT EXISTS oauth_flow (
    state_hash TEXT PRIMARY KEY,
    verifier TEXT NOT NULL,
    nonce TEXT NOT NULL,
    expires BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_limit (
    key TEXT PRIMARY KEY,
    "window" BIGINT NOT NULL,
    requests INTEGER NOT NULL
);
