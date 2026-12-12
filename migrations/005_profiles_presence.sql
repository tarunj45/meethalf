CREATE TABLE IF NOT EXISTS preferences (
    identity TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS room_presence (
    room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    identity TEXT NOT NULL,
    seen BIGINT NOT NULL,
    PRIMARY KEY (room_id, identity)
);
CREATE INDEX IF NOT EXISTS room_presence_seen_idx ON room_presence(seen);
