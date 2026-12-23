"""每日定时重启与重启前公告。"""
import asyncio
import json
import logging
import re
from datetime import datetime, time as day_time, timedelta

from .. import audit, config
from . import process, updater

log = logging.getLogger("dst-panel.scheduler")


def _values() -> dict:
    return {
        "enabled": bool(config.get("schedule_restart_enabled", False)),
        "time": config.get("schedule_restart_time", "04:00"),
        "notice_minutes": int(config.get("schedule_restart_notice_minutes", 5)),
    }


def _at(date, value: str) -> datetime:
    hour, minute = map(int, value.split(":"))
    return datetime.combine(date, day_time(hour, minute))


def get_schedule() -> dict:
    values = _values()
    now = datetime.now()
    next_run = _at(now.date(), values["time"])
    if next_run <= now or config.get("schedule_restart_last_date") == now.date().isoformat():
        next_run += timedelta(days=1)
    return {**values,
            "next_run": next_run.timestamp() if values["enabled"] else None,
            "server_timezone": now.astimezone().strftime("%Z") or "服务器本地时间"}


def save_schedule(enabled: bool, value: str, notice_minutes: int) -> dict:
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("重启时间格式应为 HH:MM")
    if not 0 <= notice_minutes <= 30:
        raise ValueError("公告提前时间应在 0–30 分钟之间")
    cfg = config.load_config()
    old = _values()
    if old["time"] != value or old["notice_minutes"] != notice_minutes:
        cfg["schedule_restart_notice_date"] = ""
    cfg.update(schedule_restart_enabled=enabled, schedule_restart_time=value,
               schedule_restart_notice_minutes=notice_minutes)
    config.save_config(cfg)
    return get_schedule()


def _announce(minutes: int):
    message = f"服务器将在 {minutes} 分钟后定时重启，请提前保存并撤离危险区域。"
    process.exec_console("Master", f"c_announce({json.dumps(message, ensure_ascii=False)})", timeout=5)


def tick(now: datetime | None = None):
    now = now or datetime.now()
    values = _values()
    if not values["enabled"]:
        return
    date_key = now.date().isoformat()
    scheduled = _at(now.date(), values["time"])
    notice_at = scheduled - timedelta(minutes=values["notice_minutes"])
    running = any(process.is_running(shard) for shard in config.SHARDS)

    if (values["notice_minutes"] > 0 and notice_at <= now < scheduled and running
            and config.get("schedule_restart_notice_date") != date_key):
        cfg = config.load_config()
        cfg["schedule_restart_notice_date"] = date_key
        config.save_config(cfg)
        try:
            _announce(values["notice_minutes"])
            audit.record("系统", f"发送定时重启预告（{values['notice_minutes']} 分钟）")
        except Exception as e:
            audit.record("系统", "发送定时重启预告", status_code=500)
            log.warning("定时重启公告失败: %s", e)

    if now < scheduled or now >= scheduled + timedelta(minutes=1):
        return
    if config.get("schedule_restart_last_date") == date_key:
        return
    cfg = config.load_config()
    cfg["schedule_restart_last_date"] = date_key
    config.save_config(cfg)
    if not running:
        audit.record("系统", "定时重启（服务器未运行，已跳过）")
        return
    if updater.is_updating() or process.restart_running():
        audit.record("系统", "定时重启（已有游戏任务，已跳过）", status_code=409)
        return
    try:
        process.start_restart(list(config.SHARDS), save=True)
        audit.record("系统", "执行每日定时重启")
    except Exception as e:
        audit.record("系统", "执行每日定时重启", status_code=500)
        log.warning("定时重启创建失败: %s", e)


async def scheduler_loop():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            log.exception("定时重启任务异常")
        await asyncio.sleep(15)
