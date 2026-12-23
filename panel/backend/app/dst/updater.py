"""自动准备 SteamCMD，检查 DST 版本并在后台安装、更新或校验。"""
import os
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request

from .. import config
from . import catalog, process


class UpdateError(Exception):
    pass


STEAMCMD_URL = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz"

_state_lock = threading.Lock()
_steamcmd_lock = threading.Lock()
_latest_cache = {}
_job = {
    "status": "idle",
    "started_at": None,
    "finished_at": None,
    "attempt": 0,
    "max_attempts": 3,
    "operation": "update",
    "message": "尚未执行更新",
    "log": [],
}


def installed_build_id() -> str:
    return catalog.installed_build_id()


def steamcmd_installed() -> bool:
    return os.path.isfile(config.STEAMCMD) and os.access(config.STEAMCMD, os.X_OK)


def _ensure_steamcmd():
    if steamcmd_installed():
        return
    _append_log("===== 未检测到 SteamCMD，开始自动安装 =====")
    install_dir = os.path.dirname(config.STEAMCMD)
    os.makedirs(install_dir, exist_ok=True)
    try:
        with tempfile.NamedTemporaryFile(prefix="steamcmd_", suffix=".tar.gz", dir=install_dir) as tmp:
            with urllib.request.urlopen(STEAMCMD_URL, timeout=90) as response:
                while chunk := response.read(1024 * 1024):
                    tmp.write(chunk)
            tmp.flush()
            with tarfile.open(tmp.name, "r:gz") as archive:
                members = archive.getmembers()
                for member in members:
                    parts = member.name.replace("\\", "/").split("/")
                    if member.name.startswith(("/", "\\")) or ".." in parts or member.issym() or member.islnk():
                        raise UpdateError("SteamCMD 安装包包含不安全的路径")
                options = {"filter": "data"} if sys.version_info >= (3, 12) else {}
                archive.extractall(install_dir, members=members, **options)
        os.chmod(config.STEAMCMD, 0o755)
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError(f"自动安装 SteamCMD 失败：{e}")
    if not steamcmd_installed():
        raise UpdateError("SteamCMD 安装包已解压，但没有找到可执行文件")
    _append_log("===== SteamCMD 安装完成 =====")


def _refresh_settings_catalog():
    try:
        result = catalog.refresh()
    except RuntimeError as e:
        raise UpdateError(str(e))
    if result["output"]:
        _append_log(result["output"])
    return result["meta"]


def _running_shards() -> list:
    return [shard for shard in config.SHARDS if process.is_running(shard)]


def version_info() -> dict:
    installed = installed_build_id()
    with _state_lock:
        latest = dict(_latest_cache)
        updating = _job["status"] == "running"
        operation = _job["operation"]
    latest_id = latest.get("latest", "")
    return {
        "game_installed": os.path.exists(config.SERVER_BIN),
        "steamcmd_installed": steamcmd_installed(),
        "installed": installed,
        "latest": latest_id,
        "latest_updated_at": latest.get("latest_updated_at"),
        "checked_at": latest.get("checked_at"),
        "update_available": bool(installed and latest_id and installed != latest_id),
        "running_shards": _running_shards(),
        "updating": updating,
        "operation": operation,
    }


def check_version() -> dict:
    if is_updating():
        raise UpdateError("游戏正在更新，请等待更新完成")
    with _steamcmd_lock:
        try:
            result = subprocess.run(
                [config.STEAMCMD, "+app_info_update", "1",
                 "+app_info_print", "343050", "+quit"],
                capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            raise UpdateError("SteamCMD 版本检查超时，请稍后重试")
        except OSError as e:
            raise UpdateError(f"无法运行 SteamCMD: {e}")
    output = result.stdout + result.stderr
    match = re.search(
        r'"public"\s*\{\s*"buildid"\s+"(\d+)"\s*"timeupdated"\s+"(\d+)"',
        output, re.DOTALL)
    if not match:
        tail = "\n".join(output.splitlines()[-12:])
        raise UpdateError(f"未能读取 Steam 最新版本信息\n{tail}")
    latest = {
        "latest": match.group(1),
        "latest_updated_at": int(match.group(2)),
        "checked_at": time.time(),
    }
    with _state_lock:
        _latest_cache.clear()
        _latest_cache.update(latest)
    return version_info()


def is_updating() -> bool:
    with _state_lock:
        return _job["status"] == "running"


def get_update_status() -> dict:
    with _state_lock:
        status = dict(_job)
        status["log"] = list(_job["log"])
    status["version"] = version_info()
    return status


def _append_log(line: str):
    line = line.rstrip()
    if not line:
        return
    with _state_lock:
        _job["log"].append(line)
        if len(_job["log"]) > 300:
            del _job["log"][:-300]


def _set_job(**values):
    with _state_lock:
        _job.update(values)


def start_update(operation: str = "update"):
    if operation not in ("update", "validate"):
        raise UpdateError("未知的游戏文件操作")
    running = _running_shards()
    if running:
        raise UpdateError(f"服务器正在运行（{', '.join(running)}），请先停止服务器再操作")
    action = "检查完整性" if operation == "validate" else "更新游戏"
    with _state_lock:
        if _job["status"] == "running":
            raise UpdateError("已有游戏文件任务正在进行")
        _job.update(status="running", started_at=time.time(), finished_at=None,
                    attempt=0, operation=operation, message=f"正在准备{action}", log=[])
    thread = threading.Thread(target=_update_worker, args=(operation,), daemon=True)
    thread.start()
    return get_update_status()


def _update_worker(operation: str):
    action = "检查完整性" if operation == "validate" else "更新游戏"
    try:
        with _steamcmd_lock:
            _ensure_steamcmd()
            for attempt in range(1, 4):
                running = _running_shards()
                if running:
                    raise UpdateError(f"检测到分片运行（{', '.join(running)}），任务已中止")
                _set_job(attempt=attempt, message=f"正在{action}（第 {attempt}/3 次尝试）")
                _append_log(f"===== 开始第 {attempt} 次{action} =====")
                try:
                    child = subprocess.Popen(
                        [config.STEAMCMD, "+force_install_dir", config.DST_INSTALL_DIR,
                         "+login", "anonymous", "+app_update", "343050", "validate", "+quit"],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace", bufsize=1)
                except OSError as e:
                    raise UpdateError(f"无法启动 SteamCMD: {e}")
                assert child.stdout is not None
                for line in child.stdout:
                    _append_log(line)
                returncode = child.wait()
                if returncode == 0:
                    installed = installed_build_id()
                    message = "游戏文件完整性检查完成" if operation == "validate" else "游戏更新完成"
                    try:
                        catalog_meta = _refresh_settings_catalog()
                    except UpdateError as e:
                        raise UpdateError(f"游戏文件操作已完成，但{e}")
                    warning_count = len(catalog_meta.get("warnings", []))
                    detail = f"{message}，当前 Build ID：{installed or '未知'}，规则目录已同步"
                    if warning_count:
                        detail += f"；{warning_count} 项规则未能解析，请查看世界设置页警告"
                    _set_job(status="success", finished_at=time.time(), message=detail)
                    _append_log(f"===== {detail} =====")
                    return
                _append_log(f"===== SteamCMD 退出码 {returncode} =====")
                if attempt < 3:
                    _set_job(message=f"第 {attempt} 次{action}失败，5 秒后重试")
                    time.sleep(5)
            raise UpdateError(f"SteamCMD 连续 3 次{action}失败，请查看日志")
    except UpdateError as e:
        _set_job(status="failed", finished_at=time.time(), message=str(e))
        _append_log(f"===== 任务失败：{e} =====")
    except Exception as e:
        _set_job(status="failed", finished_at=time.time(), message=f"游戏文件任务异常：{e}")
        _append_log(f"===== 游戏文件任务异常：{e} =====")
