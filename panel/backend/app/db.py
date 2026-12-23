"""SQLite 存储：用户、分组、会话、监控指标、历史玩家与运维记录。"""
import json
import sqlite3
import threading
import time
from contextlib import contextmanager

from . import config, permissions

_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT UNIQUE NOT NULL,
    name TEXT UNIQUE COLLATE NOCASE NOT NULL,
    level INTEGER UNIQUE NOT NULL CHECK(level BETWEEN 1 AND 5),
    permissions TEXT NOT NULL,
    is_system INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'viewer' CHECK(role IN ('admin','operator','viewer')),
    group_id INTEGER REFERENCES groups(id),
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS metrics (
    ts REAL NOT NULL,
    shard TEXT NOT NULL,          -- Master / Caves / system
    cpu REAL NOT NULL,            -- 进程 CPU 百分比（单核=100）
    mem_mb REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics(ts);
CREATE TABLE IF NOT EXISTS console_shortcuts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    command TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_console_shortcuts_user ON console_shortcuts(user_id);
CREATE TABLE IF NOT EXISTS player_history (
    cluster TEXT NOT NULL,
    userid TEXT NOT NULL,
    name TEXT NOT NULL,
    first_seen REAL NOT NULL,
    last_seen REAL NOT NULL,
    last_ping INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(cluster, userid)
);
CREATE INDEX IF NOT EXISTS idx_player_history_seen ON player_history(cluster, last_seen);
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    username TEXT NOT NULL,
    action TEXT NOT NULL,
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    status_code INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_ts ON audit_logs(ts);
"""


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        config.ensure_dirs()
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA foreign_keys=ON")
        with _lock, _conn:
            _conn.executescript(SCHEMA)
            _migrate_groups()
    return _conn


def _migrate_groups():
    for role, name, level, perms, is_system in permissions.DEFAULT_GROUPS:
        _conn.execute(
            "INSERT OR IGNORE INTO groups(role, name, level, permissions, is_system) VALUES(?,?,?,?,?)",
            (role, name, level, json.dumps(sorted(perms)), is_system))
    _conn.execute("UPDATE groups SET name='服务器' WHERE role='admin' AND name='服主'")
    columns = {row["name"] for row in _conn.execute("PRAGMA table_info(users)").fetchall()}
    if "group_id" not in columns:
        _conn.execute("ALTER TABLE users ADD COLUMN group_id INTEGER REFERENCES groups(id)")
    for role, *_ in permissions.DEFAULT_GROUPS:
        _conn.execute("UPDATE users SET group_id=(SELECT id FROM groups WHERE role=?) WHERE group_id IS NULL AND role=?",
                      (role, role))
    owners = _conn.execute(
        "SELECT u.id FROM users u JOIN groups g ON g.id=u.group_id WHERE g.role='admin' ORDER BY u.id").fetchall()
    if len(owners) > 1:
        _conn.execute(
            "UPDATE users SET group_id=(SELECT id FROM groups WHERE role='operator') "
            "WHERE id IN (%s)" % ",".join("?" for _ in owners[1:]),
            tuple(row["id"] for row in owners[1:]))
    _conn.execute(
        "UPDATE users SET username='host' WHERE username='admin' "
        "AND group_id=(SELECT id FROM groups WHERE role='admin') "
        "AND NOT EXISTS(SELECT 1 FROM users WHERE username='host')")


@contextmanager
def transaction():
    with _lock, conn():
        yield conn()


def query(sql, args=()):
    with _lock:
        return conn().execute(sql, args).fetchall()


def query_one(sql, args=()):
    rows = query(sql, args)
    return rows[0] if rows else None


def execute(sql, args=()):
    with _lock, conn():
        cur = conn().execute(sql, args)
        return cur.lastrowid


def record_metric(shard: str, cpu: float, mem_mb: float):
    execute("INSERT INTO metrics(ts, shard, cpu, mem_mb) VALUES(?,?,?,?)",
            (time.time(), shard, cpu, mem_mb))


def metrics_since(ts: float):
    return query("SELECT ts, shard, cpu, mem_mb FROM metrics WHERE ts >= ? ORDER BY ts", (ts,))


def prune_metrics(older_than: float):
    execute("DELETE FROM metrics WHERE ts < ?", (older_than,))
