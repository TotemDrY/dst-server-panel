"""Mod 管理：modoverrides.lua 读写、dedicated_server_mods_setup.lua 生成、modinfo 解析。"""
import json
import os
import re
import subprocess
import threading
import urllib.parse

from .. import config
from . import luaparse, paths


class ModError(Exception):
    pass


_write_lock = threading.RLock()


def _atomic_write(path: str, content: str):
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def normalize_workshop_id(raw: str) -> str:
    """接受 123456 / workshop-123456 / 创意工坊链接，返回纯数字 id。"""
    raw = raw.strip()
    m = re.fullmatch(r"(?:workshop-)?(\d{5,12})", raw)
    if m:
        return m.group(1)
    try:
        url = urllib.parse.urlparse(raw)
    except ValueError:
        url = None
    if (url and url.scheme in ("http", "https")
            and url.hostname in ("steamcommunity.com", "www.steamcommunity.com")
            and url.path.rstrip("/") in ("/sharedfiles/filedetails", "/workshop/filedetails")):
        workshop_id = urllib.parse.parse_qs(url.query).get("id", [""])[0].strip().rstrip("/")
        if re.fullmatch(r"\d{5,12}", workshop_id):
            return workshop_id
    raise ModError(f"无法识别的创意工坊 ID: {raw!r}")


def resolve_mod_key(raw: str) -> str:
    """把输入解析为 modoverrides 中的键：workshop-<id> 或本地 Mod 目录名。"""
    raw = raw.strip()
    if raw.startswith("workshop-") or raw.isdigit():
        return f"workshop-{normalize_workshop_id(raw)}"
    if re.fullmatch(r"[A-Za-z0-9_\-]+", raw):
        return raw
    raise ModError(f"无法识别的 Mod 标识: {raw!r}")


def _mod_key(workshop_id: str) -> str:
    return f"workshop-{workshop_id}"


# ---------- modoverrides.lua ----------

def read_modoverrides(shard: str, cluster: str = None) -> dict:
    path = paths.modoverrides(shard, cluster)
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        data = luaparse.loads(f.read())
    return data if isinstance(data, dict) else {}


def _write_modoverrides(shard: str, data: dict, cluster: str = None):
    path = paths.modoverrides(shard, cluster)
    paths.backup_config_file(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _atomic_write(path, luaparse.dumps(data, header="-- 由 DST Web Panel 管理"))


def list_mods(shard: str, cluster: str = None) -> list:
    out = []
    for key, val in read_modoverrides(shard, cluster).items():
        if not isinstance(key, str):
            continue
        entry = val if isinstance(val, dict) else {}
        if key.startswith("workshop-"):
            wid = key.split("-", 1)[1]
            meta = get_mod_meta(wid)
            out.append({
                "mod_key": key,
                "workshop_id": wid,
                "enabled": entry.get("enabled", True),
                "config": entry.get("configuration_options", {}),
                "name": meta.get("name") or key,
                "version": meta.get("version", ""),
                "downloaded": meta.get("_downloaded", False),
                "local": False,
            })
        else:
            # 本地 Mod（非创意工坊）：需手动放置到安装目录 mods/ 下
            out.append({
                "mod_key": key,
                "workshop_id": "",
                "enabled": entry.get("enabled", True),
                "config": entry.get("configuration_options", {}),
                "name": key,
                "version": "",
                "downloaded": os.path.isdir(os.path.join(config.GAME_MODS_DIR, key)),
                "local": True,
            })
    return out


def add_mod(shard: str, workshop_id: str, cluster: str = None):
    wid = normalize_workshop_id(workshop_id)
    with _write_lock:
        data = read_modoverrides(shard, cluster)
        key = _mod_key(wid)
        if key in data:
            raise ModError(f"Mod {wid} 已存在于 {shard}")
        data[key] = {"configuration_options": {}, "enabled": True}
        _write_modoverrides(shard, data, cluster)
        regenerate_setup_file()


def remove_mod(shard: str, workshop_id: str, cluster: str = None):
    key = resolve_mod_key(workshop_id)
    with _write_lock:
        data = read_modoverrides(shard, cluster)
        data.pop(key, None)
        _write_modoverrides(shard, data, cluster)
        regenerate_setup_file()


def set_enabled(shard: str, workshop_id: str, enabled: bool, cluster: str = None):
    set_enabled_states(shard, {workshop_id: enabled}, cluster)


def set_enabled_states(shard: str, states: dict, cluster: str = None) -> int:
    resolved = {resolve_mod_key(key): bool(enabled) for key, enabled in states.items()}
    with _write_lock:
        data = read_modoverrides(shard, cluster)
        entries = {}
        for key in resolved:
            entry = data.get(key)
            if not isinstance(entry, dict):
                raise ModError(f"Mod {key} 不在 {shard} 中")
            entries[key] = entry
        changed = 0
        for key, entry in entries.items():
            enabled = resolved[key]
            if entry.get("enabled", True) != enabled:
                changed += 1
            entry["enabled"] = enabled
        if changed:
            _write_modoverrides(shard, data, cluster)
        return changed


def update_config(shard: str, workshop_id: str, config_values: dict, cluster: str = None):
    key = resolve_mod_key(workshop_id)
    with _write_lock:
        data = read_modoverrides(shard, cluster)
        entry = data.get(key)
        if not isinstance(entry, dict):
            raise ModError(f"Mod {key} 不在 {shard} 中")
        entry["configuration_options"] = config_values
        _write_modoverrides(shard, data, cluster)


def import_modoverrides(shard: str, content: bytes, cluster: str = None) -> dict:
    """导入本地 modoverrides.lua（整体替换该分片的 Mod 配置，原配置自动备份）。"""
    if shard not in config.SHARDS:
        raise ModError(f"未知分片: {shard}")
    if len(content) > 1024 * 1024:
        raise ModError("文件过大（modoverrides.lua 通常只有几 KB）")
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise ModError("文件编码不是 UTF-8，请上传原始的 modoverrides.lua")
    try:
        data = luaparse.loads(text)
    except luaparse.LuaParseError as e:
        raise ModError(f"文件解析失败，不是有效的 modoverrides.lua：{e}")
    if not isinstance(data, dict):
        raise ModError("modoverrides.lua 格式不正确（应为 return { ... } 表）")

    clean = {}
    workshop_ids, local_mods = [], []
    for k, v in data.items():
        if not isinstance(k, str) or not isinstance(v, dict):
            continue
        v.setdefault("enabled", True)
        v.setdefault("configuration_options", {})
        clean[k] = v
        if k.startswith("workshop-") and k.split("-", 1)[1].isdigit():
            workshop_ids.append(k.split("-", 1)[1])
        else:
            local_mods.append(k)
    if not clean:
        raise ModError("文件中没有找到任何 Mod 配置项")

    with _write_lock:
        old = read_modoverrides(shard, cluster)
        added = [k for k in clean if k not in old]
        removed = [k for k in old if k not in clean]
        _write_modoverrides(shard, clean, cluster)
        regenerate_setup_file()
    # 后台预取 Mod 信息，便于配置界面立即使用
    for wid in workshop_ids:
        request_mod_download(wid)

    return {"total": len(clean), "workshop_ids": workshop_ids,
            "local_mods": local_mods, "added": added, "removed": removed}


def replace_modoverrides(shard: str, data: dict, cluster: str = None):
    if shard not in config.SHARDS or not isinstance(data, dict):
        raise ModError("Mod 配置格式不正确")
    with _write_lock:
        _write_modoverrides(shard, data, cluster)
        regenerate_setup_file()


def sync_modoverrides(source: str, target: str, cluster: str = None) -> int:
    if source not in config.SHARDS or target not in config.SHARDS or source == target:
        raise ModError("同步源和目标必须是两个不同的分片")
    with _write_lock:
        data = read_modoverrides(source, cluster)
        _write_modoverrides(target, data, cluster)
        regenerate_setup_file()
        return len(data)


def regenerate_setup_file():
    """生成 dedicated_server_mods_setup.lua（启动时自动下载）。

    只汇总【当前运行集群】两个分片的 Mod——游戏只运行当前集群，
    编辑其他存档的 Mod 不应触发额外下载。
    """
    with _write_lock:
        ids = set()
        for shard in config.SHARDS:
            for key in read_modoverrides(shard):
                if isinstance(key, str):
                    match = re.fullmatch(r"workshop-(\d{5,12})", key)
                    if match:
                        ids.add(match.group(1))
        os.makedirs(config.GAME_MODS_DIR, exist_ok=True)
        path = os.path.join(config.GAME_MODS_DIR, "dedicated_server_mods_setup.lua")
        lines = ["-- 由 DST Web Panel 自动生成，请勿手改", ""]
        lines += [f'ServerModSetup("{wid}")' for wid in sorted(ids)]
        _atomic_write(path, "\n".join(lines) + "\n")


# ---------- modinfo.lua 解析 ----------

# modinfo 求值环境：locale 模拟游戏客户端语言（简体中文），
# 使 `L and "English" or "中文"` 这类多语言分支取中文
MODINFO_LOCALE = {"locale": "zh"}
MODMETA_CACHE_VERSION = 2


def _build_symbols(text: str) -> dict:
    """按出现顺序解析文件中的赋值语句，构建符号表（尽力而为，失败的跳过）。

    只扫描行首赋值（含 local），右值按表达式求值（支持 and/or/not/比较/拼接）。
    """
    symbols = dict(MODINFO_LOCALE)
    for m in re.finditer(r"^[ \t]*(?:local[ \t]+)?([A-Za-z_]\w*)[ \t]*=[ \t]*",
                         text, re.MULTILINE):
        name = m.group(1)
        if name in symbols:
            continue
        try:
            symbols[name] = luaparse.parse_expression(text, m.end(), symbols)
        except luaparse.LuaParseError:
            continue
    return symbols


def _extract_scalar(text: str, key: str, symbols: dict):
    """提取 `key = <表达式>` 的值（支持拼接与 and/or 分支）。"""
    m = re.search(rf"^[ \t]*{key}[ \t]*=[ \t]*", text, re.MULTILINE)
    if not m:
        return None
    try:
        v = luaparse.parse_expression(text, m.end(), symbols)
    except luaparse.LuaParseError:
        return None
    if isinstance(v, (dict, list)):
        return None
    return v


def _balanced_block(text: str, start: int) -> str:
    """从 start 处的 '{' 开始返回配平块（含花括号，忽略字符串/长字符串/注释）。"""
    depth, i, in_str = 0, start, None
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
        elif c in ("\"", "'"):
            in_str = c
        elif c == "[":
            m = re.match(r"\[(=*)\[", text[i:])
            if m:  # 长字符串 [[...]]，整体跳过
                close = re.search(r"\]" + m.group(1) + r"\]", text[i + m.end():])
                if close:
                    i += m.end() + close.end()
                    continue
        elif c == "-" and text[i:i + 2] == "--":
            block_comment = re.match(r"--\[(=*)\[", text[i:])
            if block_comment:
                close = re.search(r"\]" + block_comment.group(1) + r"\]",
                                  text[i + block_comment.end():])
                if not close:
                    raise luaparse.LuaParseError("块注释未闭合")
                i += block_comment.end() + close.end()
                continue
            nl = text.find("\n", i)
            if nl == -1:
                break
            i = nl
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    raise luaparse.LuaParseError("块未闭合")


def _extract_table(text: str, key: str, symbols: dict = None):
    """提取 `key = { ... }` 的表文本并解析（括号配平，忽略字符串与注释）。

    表内引用变量（如 options = keyslist、L and ".." or ".."）时带符号表求值。
    """
    m = re.search(rf"^{key}\s*=\s*{{", text, re.MULTILINE)
    if not m:
        return None
    if symbols is None:
        symbols = _build_symbols(text[:m.start()])
    try:
        block = _balanced_block(text, m.end() - 1)
    except luaparse.LuaParseError:
        return None
    try:
        return luaparse.loads("return " + block, symbols)
    except luaparse.LuaParseError:
        return None


def _mod_dir_candidates(workshop_id: str) -> list:
    """Mod 文件可能的位置：游戏内 UGC 下载（按集群/分片）、SteamCMD 预下载、安装级 mods 目录。"""
    cluster = config.get("cluster_name")
    dirs = []
    for shard in config.SHARDS:
        dirs.append(os.path.join(config.UGC_MODS_DIR, cluster, shard,
                                 "content", "322330", workshop_id))
    dirs.append(os.path.join(config.STEAM_WORKSHOP_DIR, workshop_id))
    dirs.append(os.path.join(config.GAME_MODS_DIR, _mod_key(workshop_id)))
    return dirs


# ---------- 后台预下载 Mod（读取配置项定义用，无需开服） ----------

_download_queue = []
_download_status = {}   # wid -> "pending" | "downloading" | "done" | "failed"
_download_lock = threading.Lock()
_download_thread = None


def _download_worker():
    global _download_thread
    while True:
        with _download_lock:
            if not _download_queue:
                _download_thread = None
                return
            wid = _download_queue.pop(0)
            _download_status[wid] = "downloading"
        try:
            r = subprocess.run(
                [config.STEAMCMD, "+login", "anonymous",
                 "+workshop_download_item", "322330", wid, "+quit"],
                capture_output=True, text=True, timeout=300)
            ok = "Success" in (r.stdout + r.stderr) and \
                os.path.isdir(os.path.join(config.STEAM_WORKSHOP_DIR, wid))
        except (subprocess.TimeoutExpired, OSError):
            ok = False
        with _download_lock:
            _download_status[wid] = "done" if ok else "failed"
        # 下载完成后清掉 meta 缓存以便重新解析
        try:
            os.remove(os.path.join(config.DATA_DIR, "modmeta", f"{wid}.json"))
        except OSError:
            pass


def request_mod_download(workshop_id: str) -> str:
    """请求后台下载 Mod（用于读取 modinfo）。返回当前状态。"""
    global _download_thread
    if os.path.exists(os.path.join(config.STEAM_WORKSHOP_DIR, workshop_id, "modinfo.lua")):
        return "done"
    with _download_lock:
        status = _download_status.get(workshop_id)
        if status in ("pending", "downloading"):
            return status
        _download_status[workshop_id] = "pending"
        _download_queue.append(workshop_id)
        if _download_thread is None or not _download_thread.is_alive():
            _download_thread = threading.Thread(target=_download_worker, daemon=True)
            _download_thread.start()
    return "pending"


def download_status(workshop_id: str) -> str:
    with _download_lock:
        return _download_status.get(workshop_id, "")


def _cleanup_prefetch_copy(workshop_id: str):
    """游戏自己的 UGC 副本已存在时，删除面板预下载的缓存副本（避免重复占用磁盘）。"""
    if download_status(workshop_id) in ("pending", "downloading"):
        return
    prefetch_dir = os.path.join(config.STEAM_WORKSHOP_DIR, workshop_id)
    if not os.path.isdir(prefetch_dir):
        return
    cluster = config.get("cluster_name")
    for shard in config.SHARDS:
        game_copy = os.path.join(config.UGC_MODS_DIR, cluster, shard,
                                 "content", "322330", workshop_id, "modinfo.lua")
        if os.path.exists(game_copy):
            import shutil
            shutil.rmtree(prefetch_dir, ignore_errors=True)
            return


def _normalize_config_options(value) -> list:
    if isinstance(value, dict):
        if "name" in value:
            value = [value]
        elif all(isinstance(key, int) for key in value):
            value = [value[key] for key in sorted(value)]
        else:
            return []
    if not isinstance(value, list):
        return []
    normalized = []
    for option in value:
        if not isinstance(option, dict) or not isinstance(option.get("name"), str):
            continue
        option = dict(option)
        choices = option.get("options")
        if isinstance(choices, dict):
            if all(isinstance(key, int) for key in choices):
                choices = [choices[key] for key in sorted(choices)]
            else:
                choices = []
        if not isinstance(choices, list):
            choices = []
        option["options"] = [choice for choice in choices if isinstance(choice, dict)]
        normalized.append(option)
    return normalized


def get_mod_meta(workshop_id: str) -> dict:
    """从已下载的 modinfo.lua 读取名称/版本/配置项定义，带缓存。

    未下载时自动触发后台预下载，返回 downloading 状态。
    """
    modinfo = None
    for d in _mod_dir_candidates(workshop_id):
        candidate = os.path.join(d, "modinfo.lua")
        if os.path.exists(candidate):
            modinfo = candidate
            break
    if modinfo:
        _cleanup_prefetch_copy(workshop_id)
    cache_dir = os.path.join(config.DATA_DIR, "modmeta")
    cache_file = os.path.join(cache_dir, f"{workshop_id}.json")
    if not modinfo:
        status = request_mod_download(workshop_id)
        return {"_downloaded": False,
                "downloading": status in ("pending", "downloading"),
                "download_failed": status == "failed"}
    mtime = os.path.getmtime(modinfo)
    try:
        with open(cache_file) as f:
            cached = json.load(f)
        if (cached.get("_mtime") == mtime
                and cached.get("_cache_version") == MODMETA_CACHE_VERSION):
            return cached
    except (OSError, json.JSONDecodeError):
        pass

    with open(modinfo, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    symbols = _build_symbols(text)
    meta = {
        "_downloaded": True,
        "_mtime": mtime,
        "_cache_version": MODMETA_CACHE_VERSION,
        "name": _extract_scalar(text, "name", symbols) or f"workshop-{workshop_id}",
        "version": str(_extract_scalar(text, "version", symbols) or ""),
        "description": (str(_extract_scalar(text, "description", symbols) or ""))[:500],
        "config_options": _normalize_config_options(
            _extract_table(text, "configuration_options", symbols)),
    }
    os.makedirs(cache_dir, exist_ok=True)
    try:
        _atomic_write(cache_file, json.dumps(meta, ensure_ascii=False))
    except OSError:
        pass
    return meta
