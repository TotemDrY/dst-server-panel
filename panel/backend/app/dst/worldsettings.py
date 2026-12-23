"""世界设置（worldgenoverride.lua 中 overrides 表内的设置项）读取与修改。

当前版本 worldgenoverride.lua 格式（游戏重写时会带 KLEI 版本头）：
    KLEI     1
    return {
        override_enabled = true,
        worldgen_preset = "SURVIVAL_TOGETHER",   -- Master；Caves 为 "DST_CAVE"
        settings_preset = "SURVIVAL_TOGETHER",
        overrides = { hounds = "often", ... },   -- worldgen 与 settings 覆盖项平铺
    }

设置项目录（catalog）由 tools/extract_settings_catalog.py 从游戏脚本生成。
本模块只管理 catalog 中收录的 settings 键；overrides 里的其他键
（生成设置、Mod 注入的键等）原样保留。
"""
import json
import os
import re

from .. import config
from . import luaparse, paths

SHARD_PRESETS = {"Master": "SURVIVAL_TOGETHER", "Caves": "DST_CAVE"}


def load_catalog() -> dict:
    try:
        with open(config.CATALOG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"Master": {"groups": []}, "Caves": {"groups": []}}


def catalog_defaults(shard: str) -> dict:
    defaults = {}
    for group in load_catalog().get(shard, {}).get("groups", []):
        for s in group.get("settings", []):
            if "default" in s:
                defaults[s["key"]] = s["default"]
    return defaults


def catalog_keys(shard: str) -> set:
    keys = set()
    for group in load_catalog().get(shard, {}).get("groups", []):
        for s in group.get("settings", []):
            keys.add(s["key"])
    return keys


def validate_value(shard: str, key: str, value):
    for group in load_catalog().get(shard, {}).get("groups", []):
        for setting in group.get("settings", []):
            if setting.get("key") == key:
                allowed = [option.get("value") for option in setting.get("options", [])]
                if allowed and value not in allowed:
                    raise ValueError(f"{setting.get('name') or key} 的值 {value!r} 不受当前游戏版本支持")
                return


def _override_path(shard: str, cluster: str = None) -> str:
    return os.path.join(paths.resolve_cluster_dir(cluster), shard, "worldgenoverride.lua")


def read_override(shard: str, cluster: str = None) -> dict:
    path = _override_path(shard, cluster)
    if not os.path.exists(path):
        return {"override_enabled": True, "preset": SHARD_PRESETS[shard], "overrides": {}}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    # 游戏重写文件时会加 "KLEI     1" 版本头，解析前剥离
    text = re.sub(r"^\s*KLEI\s+\d+\s*", "", text)
    data = luaparse.loads(text)
    if not isinstance(data, dict):
        raise ValueError("worldgenoverride.lua 格式异常")
    # 兼容旧版 V1 格式（worldgen/settings 两个表）：游戏会自动升级，这里仅读取时合并
    if "overrides" not in data:
        merged = {}
        for section in ("worldgen", "settings"):
            if isinstance(data.get(section), dict):
                merged.update(data[section])
        data["overrides"] = merged
    if not isinstance(data.get("overrides"), dict):
        data["overrides"] = {}
    return data


def get_effective_settings(shard: str, cluster: str = None) -> dict:
    """catalog 默认值 + 文件中的覆盖值合并后的生效设置。"""
    effective = catalog_defaults(shard)
    data = read_override(shard, cluster)
    overrides = data.get("overrides", {})
    for k, v in overrides.items():
        if isinstance(k, str):
            effective[k] = v
    return {"settings": effective,
            "overrides": overrides,
            "override_enabled": data.get("override_enabled", True),
            "preset": data.get("preset") or data.get("worldgen_preset", "")}


def write_override(shard: str, data: dict, cluster: str = None):
    if shard not in config.SHARDS or not isinstance(data, dict):
        raise ValueError("世界配置格式不正确")
    path = _override_path(shard, cluster)
    paths.backup_config_file(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("KLEI     1\n")
        f.write(luaparse.dumps(data, header="-- 由 DST Web Panel 管理，手动修改请注意备份"))


def update_settings(shard: str, settings: dict, cluster: str = None):
    """更新 overrides 中的 settings 键（保留非 catalog 键不动），写回文件。"""
    if shard not in config.SHARDS:
        raise ValueError(f"未知分片: {shard}")
    path = _override_path(shard, cluster)
    data = read_override(shard, cluster)
    paths.backup_config_file(path)

    known = catalog_keys(shard)
    # Patch only submitted rules, preserving other settings and mod overrides.
    new_overrides = dict(data.get("overrides", {}))
    for k, v in settings.items():
        if k in known and isinstance(v, (str, int, float, bool)):
            validate_value(shard, k, v)
            new_overrides[k] = v

    data["override_enabled"] = True
    if not data.get("preset") and not data.get("worldgen_preset"):
        data["preset"] = SHARD_PRESETS[shard]
    # 清掉旧版 V1 字段，统一为当前格式
    data.pop("worldgen", None)
    data.pop("settings", None)
    data["overrides"] = new_overrides

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("KLEI     1\n")
        f.write(luaparse.dumps(data, header="-- 由 DST Web Panel 管理，手动修改请注意备份"))
