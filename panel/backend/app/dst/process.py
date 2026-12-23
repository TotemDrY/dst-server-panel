"""基于 tmux 的 DST 分片进程管理。

每个分片运行在独立 tmux 会话中（面板重启不影响游戏进程）：
- 启动：tmux 内 exec 服务器二进制，stdout/stderr 追加到 shard 目录 panel_console.log
- 控制台指令：tmux send-keys 写入 stdin，从 panel_console.log 增量读取输出
- 停止：c_save() + c_shutdown(true) 优雅关服，超时后强制 kill
"""
import os
import shlex
import signal
import subprocess
import threading
import time

from .. import config
from . import activation, paths

CONSOLE_LOG = "panel_console.log"
_console_locks = {shard: threading.Lock() for shard in config.SHARDS}


class ProcessError(Exception):
    pass


def session_name(shard: str) -> str:
    return f"dst_{config.get('cluster_name')}_{shard}"


def _run(args, check=False) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, check=check)


def tmux_available() -> bool:
    try:
        return _run(["tmux", "-V"]).returncode == 0
    except OSError:
        return False


def session_exists(shard: str) -> bool:
    try:
        return _run(["tmux", "has-session", "-t", session_name(shard)]).returncode == 0
    except OSError:
        return False


def get_pid(shard: str):
    """从 pid 文件读取并校验进程存活。"""
    try:
        with open(paths.pid_file(shard)) as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return None
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            if b"dontstarve" not in f.read():
                return None
    except OSError:
        return None
    return pid


def is_running(shard: str) -> bool:
    return session_exists(shard) and get_pid(shard) is not None


def console_log_path(shard: str) -> str:
    return os.path.join(paths.shard_dir(shard), CONSOLE_LOG)


def start(shard: str):
    from . import updater
    if updater.is_updating():
        raise ProcessError("游戏正在更新，请等待更新完成后再启动")
    if shard not in config.SHARDS:
        raise ProcessError(f"未知分片: {shard}")
    if not tmux_available():
        raise ProcessError("未安装或无法运行 tmux，无法管理游戏进程")
    if not os.path.exists(config.SERVER_BIN):
        raise ProcessError("游戏服务端未安装（缺少服务器二进制文件）")
    if not paths.cluster_exists():
        paths.ensure_cluster_skeleton()
    if is_running(shard):
        raise ProcessError(f"{shard} 已在运行")

    log_offset = _file_size(console_log_path(shard))
    bin_ = shlex.quote(config.SERVER_BIN)
    # 服务器二进制会自行 chdir 到 ../data，因此工作目录必须是 bin64
    workdir = os.path.dirname(config.SERVER_BIN)
    cmd = (f"cd {shlex.quote(workdir)} && "
           f"echo $$ > {shlex.quote(paths.pid_file(shard))}; "
           f"exec {bin_} -console -cluster {shlex.quote(config.get('cluster_name'))} "
           f"-shard {shard} >> {shlex.quote(console_log_path(shard))} 2>&1")
    r = _run(["tmux", "new-session", "-d", "-s", session_name(shard), cmd])
    if r.returncode != 0:
        raise ProcessError(f"tmux 启动失败: {r.stderr.strip()}")

    # 等待进程真正起来
    for _ in range(50):
        if get_pid(shard):
            return log_offset
        if not session_exists(shard):
            raise ProcessError("服务器进程启动后立即退出，请查看日志")
        time.sleep(0.2)
    raise ProcessError("服务器进程启动超时")


def send_keys(shard: str, text: str):
    if not session_exists(shard):
        raise ProcessError(f"{shard} 未在运行")
    r = _run(["tmux", "send-keys", "-t", session_name(shard), "-l", "--", text])
    if r.returncode != 0:
        raise ProcessError(f"发送指令失败: {r.stderr.strip()}")
    _run(["tmux", "send-keys", "-t", session_name(shard), "Enter"])


def _file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def read_from(path: str, offset: int) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            data = f.read()
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def exec_console(shard: str, command: str, timeout: float = 3.0) -> str:
    """发送 Lua 控制台指令并捕获输出（通过 console 日志增量）。"""
    if shard not in config.SHARDS:
        raise ProcessError(f"未知分片: {shard}")
    with _console_locks[shard]:
        log = console_log_path(shard)
        offset = _file_size(log)
        send_keys(shard, command)
        deadline = time.time() + timeout
        last_size = offset
        time.sleep(0.3)
        while time.time() < deadline:
            size = _file_size(log)
            if size > last_size:
                last_size = size
                time.sleep(0.25)  # 等待输出写完
                continue
            if size > offset:
                break
            time.sleep(0.1)
        return read_from(log, offset).strip()


def stop(shard: str, save: bool = True, timeout: int = 120):
    if not session_exists(shard):
        return
    if save and get_pid(shard):
        try:
            send_keys(shard, "c_save()")
            time.sleep(2)
            send_keys(shard, "c_shutdown(true)")
        except ProcessError:
            pass
    deadline = time.time() + (timeout if save else 5)
    while time.time() < deadline:
        if not session_exists(shard):
            return
        time.sleep(1)
    # 超时强杀
    pid = get_pid(shard)
    _run(["tmux", "kill-session", "-t", session_name(shard)])
    if pid:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def restart(shard: str):
    stop(shard, save=True)
    start(shard)


def wait_shard_ready(shard: str, timeout: int = 120, since_offset: int = 0) -> str:
    """等待分片世界加载完成；成功返回空字符串，失败返回具体原因。"""
    log = console_log_path(shard)
    markers = ("Sim started", "Sim paused", "Sim unpaused")
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with open(log, "rb") as f:
                if _file_size(log) < since_offset:
                    since_offset = 0
                f.seek(since_offset)
                content = f.read().decode("utf-8", errors="replace")
            if any(m in content for m in (
                    "E_INVALID_TOKEN", "No auth token could be found.",
                    "Your Server Will Not Start")):
                return "Klei Token 无效或缺失，请在服务器设置中配置有效凭证"
            if any(m in content for m in markers):
                return ""
        except OSError:
            pass
        if not is_running(shard):
            return f"{shard} 进程已退出，请查看服务器日志"
        time.sleep(2)
    return f"{shard} 未在 {timeout} 秒内在日志中报告世界就绪，请查看服务器日志"


def wait_master_ready(timeout: int = 120, since_offset: int = 0) -> bool:
    """等待 Master 世界生成/加载完成（只检查 since_offset 之后的日志）。"""
    return not wait_shard_ready("Master", timeout, since_offset)


_restart_lock = threading.Lock()
_restart_job = {
    "status": "idle",
    "operation": None,
    "targets": [],
    "restarted": [],
    "current_shard": None,
    "started_at": None,
    "finished_at": None,
    "message": "尚未执行启动或重启",
}


def _set_restart_job(**values):
    with _restart_lock:
        _restart_job.update(values)


def get_restart_status() -> dict:
    with _restart_lock:
        status = dict(_restart_job)
        status["targets"] = list(_restart_job["targets"])
        status["restarted"] = list(_restart_job["restarted"])
    return status


def restart_running() -> bool:
    with _restart_lock:
        return _restart_job["status"] == "running"


def _start_operation(targets: list, save: bool, operation: str) -> dict:
    if not paths.has_token():
        raise ProcessError("尚未配置 Klei Token，请先在服务器设置中配置有效凭证")
    label = "启动" if operation == "start" else "重启"
    with _restart_lock:
        if _restart_job["status"] == "running":
            raise ProcessError("已有启动或重启任务正在进行，请等待完成")
        _restart_job.update(
            status="running", operation=operation, targets=list(targets), restarted=[],
            current_shard=None, started_at=time.time(), finished_at=None,
            message=f"正在准备{label}")
    thread = threading.Thread(target=_operation_worker, args=(list(targets), save, operation), daemon=True)
    thread.start()
    return get_restart_status()


def start_restart(targets: list, save: bool = True) -> dict:
    return _start_operation(targets, save, "restart")


def start_startup(targets: list) -> dict:
    return _start_operation(targets, False, "start")


def _operation_worker(targets: list, save: bool, operation: str):
    names = {"Master": "森林", "Caves": "洞穴"}
    label = "启动" if operation == "start" else "重启"
    try:
        if operation == "restart":
            for shard in targets:
                _set_restart_job(current_shard=shard,
                                 message=f"正在保存并停止{names[shard]}分片")
                stop(shard, save=save)
        for shard in targets:
            _set_restart_job(current_shard=shard,
                             message=f"正在启动{names[shard]}分片")
            offset = start(shard)
            _set_restart_job(message=f"正在等待{names[shard]}世界加载完成")
            error = wait_shard_ready(shard, timeout=120, since_offset=offset or 0)
            if error:
                raise ProcessError(f"{names[shard]}分片启动失败：{error}")
            with _restart_lock:
                _restart_job["restarted"].append(shard)
        if set(targets) == set(config.SHARDS):
            active_cluster = config.get("cluster_name")
            activation.capture(active_cluster)
            activation.clear(active_cluster)
        shard_text = "与".join(names[s] for s in targets)
        _set_restart_job(status="success", current_shard=None, finished_at=time.time(),
                         message=f"{shard_text}分片已{label}并就绪")
    except ProcessError as e:
        _set_restart_job(status="failed", finished_at=time.time(), message=str(e))
    except Exception as e:
        _set_restart_job(status="failed", finished_at=time.time(),
                         message=f"{label}任务异常：{e}")


def tail_log(shard: str, lines: int = 200) -> str:
    for path in (paths.server_log(shard), console_log_path(shard)):
        if os.path.exists(path):
            break
    else:
        return ""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 512 * 1024))
            data = f.read().decode("utf-8", errors="replace")
        return "\n".join(data.splitlines()[-lines:])
    except OSError as e:
        return f"<读取日志失败: {e}>"


def proc_stats(pid: int):
    """返回 (utime+stime jiffies, rss_bytes)。"""
    try:
        with open(f"/proc/{pid}/stat") as f:
            parts = f.read().rsplit(")", 1)[1].split()
        jiffies = int(parts[11]) + int(parts[12])  # utime + stime
        rss = int(parts[21]) * os.sysconf("SC_PAGE_SIZE")
        return jiffies, rss
    except (OSError, IndexError, ValueError):
        return None


def system_stats():
    """(cpu_jiffies_total, cpu_jiffies_idle, mem_total_mb, mem_avail_mb)"""
    with open("/proc/stat") as f:
        fields = f.readline().split()[1:]
    vals = [int(x) for x in fields]
    total = sum(vals)
    idle = vals[3] + vals[4]  # idle + iowait
    mem_total = mem_avail = 0
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemTotal:"):
                mem_total = int(line.split()[1]) // 1024
            elif line.startswith("MemAvailable:"):
                mem_avail = int(line.split()[1]) // 1024
    return total, idle, mem_total, mem_avail
