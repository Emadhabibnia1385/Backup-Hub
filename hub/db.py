"""SQLite storage: one connection per thread, WAL, writes serialised by a lock."""
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

DATA = Path(os.environ.get("HUB_DATA", "/var/lib/backup-hub"))
_local = threading.local()
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS servers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  mode TEXT NOT NULL,                       -- agent | ssh | api | legacy
  panel TEXT NOT NULL DEFAULT 'auto',
  paths TEXT NOT NULL DEFAULT '[]',
  address TEXT NOT NULL DEFAULT '',
  secrets TEXT,                             -- encrypted JSON
  host_key TEXT,
  token_hash TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  interval_minutes INTEGER NOT NULL,
  keep_last INTEGER, keep_daily INTEGER, keep_weekly INTEGER,   -- NULL follows the settings
  destinations TEXT,                        -- JSON list of ids, NULL is all
  detected TEXT NOT NULL DEFAULT '[]',
  agent_version TEXT, hostname TEXT,
  last_seen INTEGER, last_ok_at INTEGER, last_error TEXT,
  fail_count INTEGER NOT NULL DEFAULT 0,
  next_run_at INTEGER NOT NULL DEFAULT 0,
  alerted INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS enrollments (
  code_hash TEXT PRIMARY KEY, server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
  cause TEXT NOT NULL, status TEXT NOT NULL,      -- running | ok | unchanged | partial | failed
  started_at INTEGER NOT NULL, finished_at INTEGER,
  saved INTEGER NOT NULL DEFAULT 0, same INTEGER NOT NULL DEFAULT 0, error TEXT
);
CREATE INDEX IF NOT EXISTS runs_server ON runs(server_id, id);
CREATE INDEX IF NOT EXISTS runs_time ON runs(started_at);
CREATE INDEX IF NOT EXISTS runs_open ON runs(server_id) WHERE status = 'running';
CREATE TABLE IF NOT EXISTS backups (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
  run_id INTEGER,
  panel TEXT NOT NULL, flavour TEXT NOT NULL DEFAULT '', panel_version TEXT NOT NULL DEFAULT '',
  engine TEXT NOT NULL, path TEXT NOT NULL, size INTEGER NOT NULL,
  sha256 TEXT NOT NULL, content_hash TEXT NOT NULL,
  counts TEXT NOT NULL DEFAULT '{}', notes TEXT NOT NULL DEFAULT '[]',
  pinned INTEGER NOT NULL DEFAULT 0,
  checked_at INTEGER NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS backups_server ON backups(server_id, panel, created_at);
CREATE TABLE IF NOT EXISTS destinations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL, name TEXT NOT NULL, chat_id TEXT NOT NULL, secrets TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  every_minutes INTEGER NOT NULL DEFAULT 60,
  encrypt INTEGER NOT NULL DEFAULT 1, discreet INTEGER NOT NULL DEFAULT 1, alerts INTEGER NOT NULL DEFAULT 1,
  last_ok_at INTEGER, last_error TEXT, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  destination_id INTEGER NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
  server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
  panel TEXT NOT NULL, backup_id INTEGER NOT NULL,
  manual INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,                     -- pending | ok | failed
  attempts INTEGER NOT NULL DEFAULT 0, next_try_at INTEGER NOT NULL,
  parts_total INTEGER NOT NULL DEFAULT 0, parts_done INTEGER NOT NULL DEFAULT 0,
  error TEXT, created_at INTEGER NOT NULL, finished_at INTEGER
);
CREATE INDEX IF NOT EXISTS deliveries_pair ON deliveries(destination_id, server_id, panel, id);
CREATE INDEX IF NOT EXISTS deliveries_backup ON deliveries(backup_id);
"""

DEFAULTS = {
    "interval_minutes": 60, "keep_last": 24, "keep_daily": 14, "keep_weekly": 8,
    "max_upload_mb": 4096, "public_url": "", "legacy_enabled": False, "legacy_token_hash": "",
    "archive_password": "",   # encrypted
    "disk_alerted": False,
    "language": "en",         # of alerts and captions; the web panel sets it along with its own
}


def now():
    return int(time.time())


def connection():
    con = getattr(_local, "con", None)
    if con is None or _local.path != DATA:
        DATA.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(DATA / "hub.db", timeout=30, isolation_level=None, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA synchronous=NORMAL")
        _local.con, _local.path = con, DATA
    return con


def init():
    with _lock:
        connection().executescript(SCHEMA)
        os.chmod(DATA, 0o700)
        os.chmod(DATA / "hub.db", 0o600)


@contextmanager
def tx():
    with _lock:
        con = connection()
        if con.in_transaction:
            yield con
            return
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise


def rows(sql, *args):
    return [dict(row) for row in connection().execute(sql, args)]


def one(sql, *args):
    row = connection().execute(sql, args).fetchone()
    return dict(row) if row else None


def value(sql, *args):
    row = connection().execute(sql, args).fetchone()
    return row[0] if row else None


def execute(sql, *args):
    with tx() as con:
        return con.execute(sql, args)


def insert(table, **values):
    names = ", ".join(values)
    marks = ", ".join("?" * len(values))
    return execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", *values.values()).lastrowid


def update(table, ident, **values):
    if values:
        sets = ", ".join(f"{name} = ?" for name in values)
        execute(f"UPDATE {table} SET {sets} WHERE id = ?", *values.values(), ident)


def setting(key):
    raw = value("SELECT value FROM settings WHERE key = ?", key)
    return json.loads(raw) if raw is not None else DEFAULTS[key]


def set_setting(key, data):
    assert key in DEFAULTS, key
    execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            key, json.dumps(data))
