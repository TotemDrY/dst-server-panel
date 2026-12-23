"""按存档记录待生效配置，并与最近一次完整启动时实际加载的配置比对。"""
import hashlib
import json
import os
import threading
import time

from .. import config
from . import clusterini, luaparse

_lock = threading.Lock()

_CONFIG_REASONS = {"世界设置", "Mod 列表", "Mod 启停", "Mod 配置", "集群配置", "Klei Token", "配置迁移"}
_CONFIG_FILES = {
    "cluster.ini": "ini",
    "cluster_token.txt": "text",
    "Master/worldgenoverride.lua": "lua",
    "Caves/worldgenoverride.lua": "lua",
    "Master/modoverrides.lua": "lua",
    "Caves/modoverrides.lua": "lua",
}


def _fingerprints(cluster: str) -> dict:
    from . import paths
    root = paths.resolve_cluster_dir(cluster)
    result = {}
    for relative, kind in _CONFIG_FILES.items():
        try:
            with open(os.path.join(root, relative), encoding="utf-8", errors="replace") as f:
                content = f.read()
            if kind == "ini":
                value = clusterini.loads(content)
            elif kind == "lua":
                try:
                    value = luaparse.loads(content)
                except Exception:
                    value = content
            else:
                value = content.strip()
        except OSError:
            value = None
        normalized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        result[relative] = hashlib.sha256(normalized.encode()).hexdigest()
    return result


def capture(cluster: str):
    fingerprints = _fingerprints(cluster)
    with _lock:
        cfg = config.load_config()
        snapshots = dict(cfg.get("running_config_snapshots", {}))
        snapshots[cluster] = {"files": fingerprints, "captured_at": time.time()}
        cfg["running_config_snapshots"] = snapshots
        config.save_config(cfg)


def matches_running(cluster: str) -> bool:
    snapshot = config.get("running_config_snapshots", {}).get(cluster)
    if not snapshot:
        return False
    return _fingerprints(cluster) == snapshot.get("files", {})


def mark(cluster: str, reason: str):
    matches = reason in _CONFIG_REASONS and matches_running(cluster)
    with _lock:
        cfg = config.load_config()
        pending = dict(cfg.get("restart_pending", {}))
        previous = pending.get(cluster, {})
        reasons = list(previous.get("reasons", []))
        if reason not in reasons:
            reasons.append(reason)
        if matches:
            reasons = [item for item in reasons if item not in _CONFIG_REASONS]
        if reasons:
            pending[cluster] = {"reasons": reasons, "updated_at": time.time()}
        else:
            pending.pop(cluster, None)
        cfg["restart_pending"] = pending
        config.save_config(cfg)


def clear(cluster: str):
    with _lock:
        cfg = config.load_config()
        pending = dict(cfg.get("restart_pending", {}))
        if cluster not in pending:
            return
        pending.pop(cluster)
        cfg["restart_pending"] = pending
        config.save_config(cfg)


def forget(cluster: str):
    with _lock:
        cfg = config.load_config()
        pending = dict(cfg.get("restart_pending", {}))
        snapshots = dict(cfg.get("running_config_snapshots", {}))
        pending.pop(cluster, None)
        snapshots.pop(cluster, None)
        cfg["restart_pending"] = pending
        cfg["running_config_snapshots"] = snapshots
        config.save_config(cfg)


def entries() -> list:
    from . import paths
    existing = {row["dir"] for row in paths.list_local_clusters()}
    pending = config.get("restart_pending", {})
    rows = [{"cluster": cluster, "reasons": list(value.get("reasons", [])),
             "updated_at": value.get("updated_at", 0)}
            for cluster, value in pending.items() if cluster in existing]
    return sorted(rows, key=lambda row: row["updated_at"], reverse=True)
