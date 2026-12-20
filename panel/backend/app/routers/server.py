"""服务器状态、启停、日志、监控指标。"""
import os
import re
import threading
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import config, db, deps
from ..dst import metrics, paths, players, process, updater

router = APIRouter(prefix="/server", tags=["server"])

_status_cache = {"ts": 0, "data": None, "cluster": None}
_status_lock = threading.Lock()
STATUS_CACHE_TTL = 10


def _version_from_log() -> str:
    try:
        with open(paths.server_log("Master"), "r", encoding="utf-8", errors="replace") as f:
            head = f.read(20000)
        m = re.search(r"Version: (\d+)", head)
        return m.group(1) if m else ""
    except OSError:
        return ""


def _shard_status(shard: str) -> dict:
    latest = metrics.latest().get(shard, {})
    running = process.is_running(shard)
    pid = process.get_pid(shard) if running else None
    started_at = None
    if pid:
        try:
            started_at = os.path.getmtime(paths.pid_file(shard))
        except OSError:
            pass
    return {
        "running": running,
        "pid": pid,
        "cpu": latest.get("cpu", 0.0) if running else 0.0,
        "mem_mb": latest.get("mem_mb", 0.0) if running else 0.0,
        "started_at": started_at,
        "port": config.SHARD_PORTS[shard],
    }


@router.get("/status")
def status(user=Depends(deps.require_permission("dashboard.view"))):
    cluster_name = config.get("cluster_name")
    with _status_lock:
        now = time.time()
        if (_status_cache["data"] and _status_cache["cluster"] == cluster_name
                and now - _status_cache["ts"] < STATUS_CACHE_TTL):
            cached = _status_cache["data"]
        else:
            cached = None
    if cached is None:
        game = players.cluster_status()  # 控制台查询，较慢
        with _status_lock:
            _status_cache.update(ts=time.time(), data=game, cluster=cluster_name)
    else:
        game = cached

    latest = metrics.latest()
    return {
        "cluster_name": cluster_name,
        "has_token": paths.has_token(),
        "game_installed": os.path.exists(config.SERVER_BIN),
        "tmux_ok": process.tmux_available(),
        "shards": {s: _shard_status(s) for s in config.SHARDS},
        "game": game,
        "system": latest.get("system", {}),
        "version": _version_from_log(),
    }


class ShardActionBody(BaseModel):
    shard: str = "all"          # Master / Caves / all
    save: bool = True


def _target_shards(shard: str) -> list:
    if shard == "all":
        return list(config.SHARDS)
    if shard in config.SHARDS:
        return [shard]
    raise HTTPException(status_code=400, detail=f"未知分片: {shard}")


@router.post("/start")
def start(body: ShardActionBody, user=Depends(deps.require_permission("server.control"))):
    if process.restart_running():
        raise HTTPException(status_code=409, detail="服务器正在重启，请等待完成后再启动")
    targets = _target_shards(body.shard)
    started, errors = [], []
    for s in targets:
        try:
            offset = process.start(s)
            started.append(s)
            if s == "Master" and len(targets) > 1:
                if not process.wait_master_ready(timeout=120, since_offset=offset or 0):
                    raise process.ProcessError("Master 未在 120 秒内就绪，请查看服务器日志")
        except process.ProcessError as e:
            errors.append(f"{s}: {e}")
    if errors:
        raise HTTPException(status_code=500, detail="；".join(errors))
    return {"started": started}


@router.post("/stop")
def stop(body: ShardActionBody, user=Depends(deps.require_permission("server.control"))):
    if process.restart_running():
        raise HTTPException(status_code=409, detail="服务器正在重启，请等待完成后再停止")
    targets = _target_shards(body.shard)
    for s in targets:
        process.stop(s, save=body.save)
    return {"stopped": targets}


@router.get("/restart")
def restart_status(user=Depends(deps.require_permission("dashboard.view"))):
    return process.get_restart_status()


@router.post("/restart", status_code=202)
def restart(body: ShardActionBody, user=Depends(deps.require_permission("server.control"))):
    targets = _target_shards(body.shard)
    return process.start_restart(targets, save=body.save)


@router.get("/version")
def game_version(user=Depends(deps.require_permission("server.update"))):
    return updater.version_info()


@router.post("/version/check")
def check_game_version(user=Depends(deps.require_permission("server.update"))):
    try:
        return updater.check_version()
    except updater.UpdateError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/update")
def game_update_status(user=Depends(deps.require_permission("server.update"))):
    return updater.get_update_status()


class GameUpdateBody(BaseModel):
    operation: Literal["update", "validate"] = "update"


@router.post("/update")
def update_game(body: GameUpdateBody | None = None, user=Depends(deps.require_permission("server.update"))):
    try:
        return updater.start_update(body.operation if body else "update")
    except updater.UpdateError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/logs")
def logs(shard: str = Query("Master"), lines: int = Query(200, ge=10, le=2000),
         user=Depends(deps.require_permission("dashboard.view"))):
    if shard not in config.SHARDS:
        raise HTTPException(status_code=400, detail="未知分片")
    return {"log": process.tail_log(shard, lines)}


@router.get("/metrics")
def get_metrics(hours: float = Query(1, ge=0.1, le=48),
                user=Depends(deps.require_permission("dashboard.view"))):
    rows = db.metrics_since(time.time() - hours * 3600)
    series = {}
    for r in rows:
        series.setdefault(r["shard"], []).append(
            {"ts": r["ts"], "cpu": r["cpu"], "mem_mb": r["mem_mb"]})
    return {"series": series}
