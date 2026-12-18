"""后台资源采样：每 N 秒记录各分片进程与系统整体的 CPU/内存。"""
import asyncio
import os
import time

from .. import config, db
from . import process

_last_proc = {}     # shard -> (jiffies, ts)
_last_sys = None    # (total, idle, ts)
_latest = {}        # shard/system -> dict


def _sample_shard(shard: str):
    pid = process.get_pid(shard)
    if not pid:
        _last_proc.pop(shard, None)
        _latest[shard] = {"running": False, "cpu": 0.0, "mem_mb": 0.0, "pid": None}
        return
    stats = process.proc_stats(pid)
    if not stats:
        return
    jiffies, rss = stats
    now = time.time()
    cpu = 0.0
    if shard in _last_proc:
        last_j, last_ts = _last_proc[shard]
        dt = now - last_ts
        if dt > 0:
            hz = os.sysconf("SC_CLK_TCK")
            cpu = max(0.0, (jiffies - last_j) / hz / dt * 100)
    _last_proc[shard] = (jiffies, now)
    mem_mb = rss / 1024 / 1024
    _latest[shard] = {"running": True, "cpu": round(cpu, 1),
                      "mem_mb": round(mem_mb, 1), "pid": pid}
    db.record_metric(shard, round(cpu, 1), round(mem_mb, 1))


def _sample_system():
    global _last_sys
    total, idle, mem_total, mem_avail = process.system_stats()
    now = time.time()
    cpu = 0.0
    if _last_sys:
        lt, li, lts = _last_sys
        dt_total, dt_idle = total - lt, idle - li
        if dt_total > 0 and now > lts:
            cpu = max(0.0, (1 - dt_idle / dt_total) * 100)
    _last_sys = (total, idle, now)
    used = mem_total - mem_avail
    _latest["system"] = {"cpu": round(cpu, 1), "mem_total_mb": mem_total,
                         "mem_used_mb": used,
                         "mem_percent": round(used / mem_total * 100, 1) if mem_total else 0,
                         "load": os.getloadavg()[0]}
    db.record_metric("system", round(cpu, 1), float(used))


def sample_once():
    for shard in config.SHARDS:
        try:
            _sample_shard(shard)
        except Exception:
            pass
    try:
        _sample_system()
    except Exception:
        pass


def latest() -> dict:
    return dict(_latest)


async def sampler_loop():
    interval = config.get("metrics_interval", 30)
    retention = config.get("metrics_retention_hours", 48) * 3600
    while True:
        sample_once()
        db.prune_metrics(time.time() - retention)
        await asyncio.sleep(interval)
