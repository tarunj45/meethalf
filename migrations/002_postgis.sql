CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE IF NOT EXISTS discovered_venues (
    id TEXT PRIMARY KEY,
    point geography(Point,4326) NOT NULL,
    data TEXT NOT NULL,
    fetched BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS discovered_venue_geo_idx ON discovered_venues USING GIST(point);
