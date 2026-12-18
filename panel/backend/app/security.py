"""密码哈希、会话令牌、登录限流。"""
import hashlib
import hmac
import json
import secrets
import threading
import time

from . import db

SESSION_TTL = 7 * 24 * 3600  # 7 天
_PBKDF2_ITER = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITER)
    return f"pbkdf2${_PBKDF2_ITER}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt_hex, hash_hex = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def create_session(user_id: int) -> str:
    token = secrets.token_hex(32)
    now = time.time()
    db.execute("INSERT INTO sessions(token, user_id, created_at, expires_at) VALUES(?,?,?,?)",
               (token, user_id, now, now + SESSION_TTL))
    # 顺手清理过期会话
    db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
    return token


def get_session_user(token: str):
    if not token:
        return None
    row = db.query_one(
        "SELECT u.id, u.username, u.must_change_password, s.expires_at, "
        "g.id AS group_id, g.role, g.name AS role_name, g.level, g.permissions "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "JOIN groups g ON g.id = u.group_id WHERE s.token = ?", (token,))
    if not row:
        return None
    if row["expires_at"] < time.time():
        db.execute("DELETE FROM sessions WHERE token = ?", (token,))
        return None
    user = dict(row)
    try:
        user["permissions"] = json.loads(user["permissions"])
    except (TypeError, json.JSONDecodeError):
        user["permissions"] = []
    return user


def destroy_session(token: str):
    db.execute("DELETE FROM sessions WHERE token = ?", (token,))


# ---- 登录限流：同一 IP+用户名 连续失败 5 次锁定 5 分钟 ----
_attempts = {}
_att_lock = threading.Lock()
MAX_FAILS = 5
LOCK_TIME = 300


def login_throttle(key: str):
    """返回剩余锁定秒数，0 表示未锁定。"""
    with _att_lock:
        now = time.time()
        fails, lock_until = _attempts.get(key, (0, 0))
        if lock_until > now:
            return max(1, int(lock_until - now))
        if lock_until:
            _attempts.pop(key, None)
        return 0


def record_login_fail(key: str):
    with _att_lock:
        fails, _ = _attempts.get(key, (0, 0))
        fails += 1
        lock_until = time.time() + LOCK_TIME if fails >= MAX_FAILS else 0
        _attempts[key] = (fails, lock_until)


def clear_login_fails(key: str):
    with _att_lock:
        _attempts.pop(key, None)
