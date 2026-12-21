"""Single-worker panel: serialize save switches with read/compare/write operations."""
from functools import wraps
import hashlib
import json
import threading

from fastapi import HTTPException

from . import config

_lock = threading.RLock()


def serialized(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        with _lock:
            return fn(*args, **kwargs)
    return call


def revision(*values):
    data = json.dumps(values, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(data.encode()).hexdigest()


def check(expected, actual):
    if not expected or expected != actual:
        raise HTTPException(409, "数据已变化，请保留草稿并重新加载后核对")


def require_active(cluster):
    current = config.get("cluster_name")
    if current != cluster:
        raise HTTPException(409, f"开服存档已切换为 {current}，本次操作已取消，请刷新后重试")
