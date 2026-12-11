CREATE TABLE IF NOT EXISTS socket_tickets (
    token_hash TEXT PRIMARY KEY,
    session_hash TEXT NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE,
    room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    expires BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS socket_ticket_expiry_idx ON socket_tickets(expires);
