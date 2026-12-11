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


def migrate():
    with connect(write=True) as conn:
        portable = ("001_initial.sql", "003_socket_tickets.sql")
        for file in portable + (("002_postgis.sql", "004_lock_down_data_api.sql") if POSTGRES else ()):
            for statement in (MIGRATIONS / file).read_text(encoding="utf-8").split(";"):
                if statement.strip():
                    execute(conn, statement)


def get_room(conn, room_id):
    row = execute(conn, "SELECT data FROM rooms WHERE id=?", (room_id,)).fetchone()
    return json.loads(row[0]) if row else None


def write_room(conn, room):
    execute(conn, "UPDATE rooms SET data=? WHERE id=?", (json.dumps(room), room["id"]))


if __name__ == "__main__":
    migrate()
