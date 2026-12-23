"""世界规则目录的版本状态、刷新与外部游戏更新检测。"""
import json
import os
import re
import subprocess
import sys
import threading

from .. import config

_lock = threading.Lock()
_last_error = ""


def installed_build_id() -> str:
    path = os.path.join(config.DST_INSTALL_DIR, "steamapps", "appmanifest_343050.acf")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            content = f.read()
    except OSError:
        return ""
    match = re.search(r'"buildid"\s+"(\d+)"', content)
    return match.group(1) if match else ""


def metadata() -> dict:
    try:
        with open(config.CATALOG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        value = data.get("_meta", {})
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def status() -> dict:
    current = installed_build_id()
    meta = metadata()
    return {
        "build_id": meta.get("build_id", ""),
        "generated_at": meta.get("generated_at"),
        "warnings": list(meta.get("warnings", [])),
        "current_build_id": current,
        "stale": bool(current and meta.get("build_id") != current),
        "last_error": _last_error,
    }


def _refresh() -> dict:
    global _last_error
    script = os.path.join(config.BASE_DIR, "tools", "extract_settings_catalog.py")
    try:
        result = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as e:
        _last_error = str(e)
        raise RuntimeError(f"世界规则目录生成失败：{e}")
    output = (result.stdout + result.stderr).strip()
    if result.returncode:
        _last_error = output[-2000:] or f"提取工具退出码 {result.returncode}"
        raise RuntimeError(f"世界规则目录生成失败：{_last_error}")
    expected = installed_build_id()
    actual = metadata().get("build_id", "")
    if expected != actual:
        _last_error = f"目录 Build ID {actual or '未知'} 与游戏 Build ID {expected or '未知'} 不一致"
        raise RuntimeError(_last_error)
    _last_error = ""
    return {"meta": metadata(), "output": output}


def refresh() -> dict:
    with _lock:
        return _refresh()


def ensure_current() -> bool:
    with _lock:
        current = installed_build_id()
        if not current or metadata().get("build_id") == current:
            return False
        _refresh()
        return True
