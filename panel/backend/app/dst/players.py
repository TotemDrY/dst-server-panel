"""玩家管理：在线与历史玩家、踢出/封禁、三个名单文件。"""
import asyncio
import json
import logging
import os
import re
import time

from .. import config, db
from . import paths, process

log = logging.getLogger("dst-panel.players")

LIST_FILES = {
    "whitelist": "whitelist.txt",
    "blocklist": "blocklist.txt",
    "adminlist": "adminlist.txt",
}

_ID_RE = re.compile(r"^[A-Za-z0-9_\-+]{3,64}$")

# 输出行允许带 [hh:mm:ss]: 日志时间戳前缀，其他前缀（如指令回显）一律拒绝
_PREFIX_RE = re.compile(r"^\s*(?:\[\d{1,2}:\d{2}:\d{2}\]:?\s*)?$")


def _marker_payloads(output: str, marker: str):
    """从控制台输出中提取 marker| 开头的数据行（拒绝指令回显行）。"""
    for line in output.splitlines():
        idx = line.find(marker)
        if idx == -1:
            continue
        if not _PREFIX_RE.match(line[:idx]):
            continue
        yield line[idx + len(marker):].strip()


class PlayerError(Exception):
    pass


def _validate_id(userid: str) -> str:
    userid = userid.strip()
    if not _ID_RE.match(userid):
        raise PlayerError(f"非法的用户 ID: {userid!r}")
    return userid


def read_list(name: str, cluster: str = None) -> list:
    if name not in LIST_FILES:
        raise PlayerError(f"未知名单: {name}")
    path = paths.list_file_path(LIST_FILES[name], cluster)
    ids = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    ids.append(line.split()[0])
    return ids


def write_list(name: str, ids: list, cluster: str = None):
    if name not in LIST_FILES:
        raise PlayerError(f"未知名单: {name}")
    clean = []
    for i in ids:
        i = _validate_id(str(i))
        if i not in clean:
            clean.append(i)
    path = paths.list_file_path(LIST_FILES[name], cluster)
    paths.backup_config_file(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for i in clean:
            f.write(i + "\n")


# ---------- 备注（面板侧存储，不写入游戏文件） ----------

def _load_notes() -> dict:
    try:
        with open(config.PLAYER_NOTES_PATH) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _save_notes(notes: dict):
    os.makedirs(os.path.dirname(config.PLAYER_NOTES_PATH), exist_ok=True)
    with open(config.PLAYER_NOTES_PATH, "w", encoding="utf-8") as f:
        json.dump(notes, f, ensure_ascii=False, indent=1)


def get_notes() -> dict:
    return _load_notes()


def set_note(userid: str, note: str):
    notes = _load_notes()
    userid = _validate_id(userid)
    if note:
        notes[userid] = note
    else:
        notes.pop(userid, None)
    _save_notes(notes)


# ---------- 在线玩家与操作 ----------

def online_players() -> list:
    if not process.is_running("Master"):
        return []
    out = process.exec_console(
        "Master",
        'for _,v in ipairs(TheNet:GetClientTable()) do if v.name ~= "[Host]" then '
        'print("DSTP|"..tostring(v.name).."|"..tostring(v.userid).."|"..tostring(v.ping or 0)) end end',
        timeout=3.0)
    players = []
    for payload in _marker_payloads(out, "DSTP|"):
        parts = payload.rsplit("|", 2)
        if len(parts) == 3:
            players.append({"name": parts[0], "userid": parts[1], "ping": parts[2]})
    return players


def record_online(cluster: str, rows: list):
    now = time.time()
    for row in rows:
        try:
            userid = _validate_id(row.get("userid", ""))
        except PlayerError:
            continue
        name = str(row.get("name") or userid)[:100]
        try:
            ping = max(0, int(row.get("ping") or 0))
        except (TypeError, ValueError):
            ping = 0
        db.execute(
            "INSERT INTO player_history(cluster, userid, name, first_seen, last_seen, last_ping) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(cluster, userid) DO UPDATE SET "
            "name=excluded.name, last_seen=excluded.last_seen, last_ping=excluded.last_ping",
            (cluster, userid, name, now, now, ping))


def history(cluster: str, query: str = "") -> list:
    query = query.strip()[:100]
    pattern = f"%{query}%"
    rows = db.query(
        "SELECT * FROM player_history WHERE cluster=? AND (?='' OR name LIKE ? OR userid LIKE ?) "
        "ORDER BY last_seen DESC LIMIT 500", (cluster, query, pattern, pattern))
    return [{"userid": row["userid"], "name": row["name"], "first_seen": row["first_seen"],
             "last_seen": row["last_seen"], "ping": row["last_ping"]} for row in rows]


def _sample_history():
    cluster = config.get("cluster_name")
    record_online(cluster, online_players())


async def history_loop():
    while True:
        try:
            if process.is_running("Master"):
                await asyncio.to_thread(_sample_history)
        except Exception as e:
            log.warning("记录历史玩家失败: %s", e)
        await asyncio.sleep(60)


def kick(userid: str) -> str:
    userid = _validate_id(userid)
    return process.exec_console("Master", f'TheNet:Kick("{userid}")')


def ban(userid: str) -> str:
    userid = _validate_id(userid)
    return process.exec_console("Master", f'TheNet:Ban("{userid}")')


def cluster_status() -> dict:
    """从 Master 查询天数/季节/在线人数。"""
    if not process.is_running("Master"):
        return {"online": False}
    out = process.exec_console(
        "Master",
        'local n=0; for _,v in ipairs(TheNet:GetClientTable()) do '
        'if v.name ~= "[Host]" then n=n+1 end end; '
        'print("DSTS|"..tostring(TheWorld.state.cycles).."|"'
        '..tostring(TheWorld.state.season).."|"..tostring(n))',
        timeout=3.0)
    for payload in _marker_payloads(out, "DSTS|"):
        parts = payload.split("|")
        if len(parts) >= 3:
            try:
                days = int(float(parts[0])) + 1
                online = int(parts[2])
            except ValueError:
                continue
            return {"online": True, "days": days, "season": parts[1],
                    "players_online": online}
    return {"online": True}
