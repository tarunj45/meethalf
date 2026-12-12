"""Portable transactional storage for the room aggregate and authentication."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DATABASE = os.getenv("DATABASE_URL", "meethalf.sqlite3")
POSTGRES = DATABASE.startswith(("postgresql://", "postgres://"))
VERCEL = os.getenv("VERCEL") == "1"
MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


@contextmanager
def connect(write=False):
    if VERCEL and not POSTGRES:
        raise RuntimeError("Set DATABASE_URL to the Supabase PostgreSQL connection string.")
    if POSTGRES:
        import psycopg
        password = os.getenv("DATABASE_PASSWORD")
        password_options = {"password": password} if password else {}
        with psycopg.connect(DATABASE, prepare_threshold=None, connect_timeout=5, **password_options) as conn:
            if write:
                conn.execute("SELECT pg_advisory_xact_lock(804618208971)")
            yield conn
    else:
        conn = sqlite3.connect(DATABASE, timeout=10, isolation_level=None)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()


def execute(conn, sql, params=()):
    return conn.execute(sql.replace("?", "%s") if POSTGRES else sql, params)


def run_migration(conn, file):
    for statement in (MIGRATIONS / file).read_text(encoding="utf-8").split(";"):
        if statement.strip():
            execute(conn, statement)


def has_profile_schema(conn):
    if POSTGRES:
        return bool(execute(conn, "SELECT to_regclass('preferences')").fetchone()[0])
    return bool(execute(conn, "SELECT 1 FROM sqlite_master WHERE name='preferences'").fetchone())


def initialize_profile_schema(conn):
    # Vercel starts without running lifespan migrations. New feature tables are
    # initialized on demand under the same transaction lock as other writes.
    if not has_profile_schema(conn):
        run_migration(conn, "005_profiles_presence.sql")
        if POSTGRES:
            for table in ("preferences", "room_presence"):
                execute(conn, f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def has_calendar_schema(conn):
    if POSTGRES:
        return bool(execute(conn, "SELECT to_regclass('calendar_feeds')").fetchone()[0])
    return bool(execute(conn, "SELECT 1 FROM sqlite_master WHERE name='calendar_feeds'").fetchone())


def initialize_calendar_schema(conn):
    if not has_calendar_schema(conn):
        run_migration(conn, "006_calendar_feeds.sql")
        if POSTGRES:
            execute(conn, "ALTER TABLE calendar_feeds ENABLE ROW LEVEL SECURITY")


def migrate():
    with connect(write=True) as conn:
        portable = ("001_initial.sql", "003_socket_tickets.sql")
        for file in portable + (("002_postgis.sql", "004_lock_down_data_api.sql") if POSTGRES else ()):
            run_migration(conn, file)
        initialize_profile_schema(conn)
        initialize_calendar_schema(conn)


def get_room(conn, room_id):
    row = execute(conn, "SELECT data FROM rooms WHERE id=?", (room_id,)).fetchone()
    return json.loads(row[0]) if row else None


def write_room(conn, room):
    execute(conn, "UPDATE rooms SET data=? WHERE id=?", (json.dumps(room), room["id"]))


def indexed_venues(areas, now, category, accessible):
    if not POSTGRES:
        return []
    with connect() as conn:
        if not execute(conn,"SELECT to_regclass('discovered_venues')").fetchone()[0]:
            return []
        matches = {}
        for (lat, lon), radius in areas:
            rows = execute(conn, "SELECT id,data FROM discovered_venues WHERE fetched>? AND "
                           "ST_DWithin(point,ST_SetSRID(ST_MakePoint(?,?),4326)::geography,?) "
                           "ORDER BY point <-> ST_SetSRID(ST_MakePoint(?,?),4326)::geography LIMIT 60",
                           (now-7*86400,lon,lat,radius,lon,lat))
            for ident, raw in rows:
                venue = json.loads(raw)
                if venue["category"] in ((category,) if category else ("Café","Restaurant")) and (
                        not accessible or venue.get("accessible") is True):
                    matches[ident] = venue
    return list(matches.values())


def index_venues(conn, venues, now):
    if not POSTGRES or not execute(conn,"SELECT to_regclass('discovered_venues')").fetchone()[0]:
        return
    public_keys = ("id","name","point","category","accessible","address","hours","website","phone",
                   "seats","indoorSeating","outdoorSeating","entryFee","entryCharge")
    rows = [(v["id"],v["point"][1],v["point"][0],json.dumps({key:v[key] for key in public_keys if key in v}),now)
            for v in venues if v["id"].startswith("osm-") and not v.get("cachedVenue")]
    if rows:
        with conn.cursor() as cursor:
            cursor.executemany("INSERT INTO discovered_venues VALUES (%s,ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography,%s,%s) "
                               "ON CONFLICT(id) DO UPDATE SET point=excluded.point,data=excluded.data,fetched=excluded.fetched "
                               "WHERE discovered_venues.fetched<excluded.fetched-1800", rows)


if __name__ == "__main__":
    migrate()
