"""配置模板及存档间的选择性配置迁移。"""
import copy
import json
import os
import re
import secrets
import threading
import time

from .. import config, edits
from . import clusterini, credentials, mods, paths, players, worldsettings


class TransferError(Exception):
    pass


SCHEMA_VERSION = 1
LIST_MODULES = ("whitelist", "blocklist", "adminlist")
MODULE_LABELS = {
    "cluster": "集群设置",
    "world_Master": "森林世界设置",
    "world_Caves": "洞穴世界设置",
    "mods_Master": "森林 Mod 配置",
    "mods_Caves": "洞穴 Mod 配置",
    "whitelist": "白名单",
    "blocklist": "黑名单",
    "adminlist": "管理员名单",
}
CONFIG_MODULES = tuple(MODULE_LABELS)
CLUSTER_KEYS = {
    ("NETWORK", "cluster_name"), ("NETWORK", "cluster_description"),
    ("GAMEPLAY", "game_mode"), ("GAMEPLAY", "max_players"),
    ("GAMEPLAY", "pvp"), ("GAMEPLAY", "pause_when_empty"),
}
MAX_TEMPLATE_SIZE = 2 * 1024 * 1024
MAX_CHANGES = 200
_MISSING = object()
_lock = threading.RLock()


def _validate_modules(modules: list, allow_empty: bool = False) -> list:
    clean = list(dict.fromkeys(modules))
    if not allow_empty and not clean:
        raise TransferError("请至少选择一个配置模块")
    if any(module not in CONFIG_MODULES for module in clean):
        raise TransferError("包含未知的配置模块")
    return clean


def _capture_cluster(cluster: str, modules: list) -> dict:
    paths.resolve_cluster_dir(cluster)
    data = {}
    if "cluster" in modules:
        ini = clusterini.read_ini(os.path.join(paths.resolve_cluster_dir(cluster), "cluster.ini"))
        data["cluster"] = {
            f"{section}.{key}": ini.get(section, {}).get(key, "")
            for section, key in sorted(CLUSTER_KEYS)
        }
    for shard in config.SHARDS:
        world_key = f"world_{shard}"
        mods_key = f"mods_{shard}"
        if world_key in modules:
            data[world_key] = worldsettings.read_override(shard, cluster)
        if mods_key in modules:
            data[mods_key] = mods.read_modoverrides(shard, cluster)
    for name in LIST_MODULES:
        if name in modules:
            data[name] = players.read_list(name, cluster)
    return data


def _template_path(template_id: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{16}", template_id):
        raise TransferError("模板 ID 不正确")
    return os.path.join(config.TEMPLATE_DIR, template_id + ".json")


def _summary(template: dict) -> dict:
    return {
        "id": template["id"], "name": template["name"],
        "created_at": template["created_at"],
        "source_cluster": template.get("source_cluster", ""),
        "modules": [key for key in CONFIG_MODULES if key in template.get("modules", {})],
    }


def _read_template(template_id: str) -> dict:
    try:
        with open(_template_path(template_id), "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise TransferError("配置模板不存在或已删除")
    except (OSError, json.JSONDecodeError) as e:
        raise TransferError(f"无法读取配置模板: {e}")
    if data.get("schema_version") != SCHEMA_VERSION or not isinstance(data.get("modules"), dict):
        raise TransferError("配置模板版本不受支持")
    return data


def _save_template(template: dict):
    config.ensure_dirs()
    path = _template_path(template["id"])
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(template, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def list_templates() -> list:
    config.ensure_dirs()
    templates = []
    for filename in os.listdir(config.TEMPLATE_DIR):
        if not filename.endswith(".json"):
            continue
        try:
            template = _read_template(filename[:-5])
            templates.append(_summary(template))
        except TransferError:
            continue
    return sorted(templates, key=lambda item: item["created_at"], reverse=True)


def create_template(name: str, source_cluster: str, modules: list) -> dict:
    name = name.strip()
    if not 1 <= len(name) <= 64:
        raise TransferError("模板名称须为 1~64 个字符")
    modules = _validate_modules(modules)
    with _lock:
        if any(item["name"].casefold() == name.casefold() for item in list_templates()):
            raise TransferError("已存在同名配置模板")
        now = time.time()
        template = {
            "schema_version": SCHEMA_VERSION,
            "id": secrets.token_hex(8),
            "name": name,
            "created_at": now,
            "source_cluster": source_cluster,
            "modules": _capture_cluster(source_cluster, modules),
        }
        _save_template(template)
        return _summary(template)


def delete_template(template_id: str):
    with _lock:
        _read_template(template_id)
        os.remove(_template_path(template_id))


def template_export(template_id: str) -> tuple:
    template = _read_template(template_id)
    return _template_path(template_id), f"{template['name']}.dst-template.json"


def _validate_import_modules(modules: dict) -> dict:
    if not modules or any(key not in CONFIG_MODULES for key in modules):
        raise TransferError("模板包含未知配置模块")
    clean = {}
    for key, value in modules.items():
        if key == "cluster":
            if not isinstance(value, dict) or any(
                    item_key not in {f"{s}.{k}" for s, k in CLUSTER_KEYS}
                    or not isinstance(item_value, (str, int, float, bool))
                    for item_key, item_value in value.items()):
                raise TransferError("模板中的集群设置格式不正确")
        elif key.startswith(("world_", "mods_")):
            if not isinstance(value, dict):
                raise TransferError(f"模板中的 {MODULE_LABELS[key]} 格式不正确")
        else:
            if not isinstance(value, list) or any(
                    not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_\-+]{3,64}", item)
                    for item in value):
                raise TransferError(f"模板中的 {MODULE_LABELS[key]} 格式不正确")
            value = list(dict.fromkeys(value))
        clean[key] = value
    try:
        encoded = json.dumps(clean, ensure_ascii=False)
    except (TypeError, ValueError, RecursionError):
        raise TransferError("模板配置包含不支持的数据")
    if len(encoded.encode("utf-8")) > MAX_TEMPLATE_SIZE:
        raise TransferError("模板配置过大")
    return clean


def import_template(content: bytes) -> dict:
    if len(content) > MAX_TEMPLATE_SIZE:
        raise TransferError("模板文件不能超过 2 MB")
    try:
        data = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise TransferError(f"模板文件不是有效的 JSON: {e}")
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise TransferError("配置模板版本不受支持")
    name = str(data.get("name", "")).strip()
    if not 1 <= len(name) <= 64:
        raise TransferError("模板名称须为 1~64 个字符")
    with _lock:
        if any(item["name"].casefold() == name.casefold() for item in list_templates()):
            raise TransferError("已存在同名配置模板，请先重命名导出的模板")
        template = {
            "schema_version": SCHEMA_VERSION,
            "id": secrets.token_hex(8),
            "name": name,
            "created_at": time.time(),
            "source_cluster": str(data.get("source_cluster", ""))[:64],
            "modules": _validate_import_modules(data.get("modules", {})),
        }
        _save_template(template)
        return _summary(template)


def _source_modules(source_type: str, source_id: str, modules: list) -> dict:
    if source_type == "save":
        return _capture_cluster(source_id, modules)
    if source_type == "template":
        template = _read_template(source_id)
        missing = [key for key in modules if key not in template["modules"]]
        if missing:
            raise TransferError("模板缺少所选模块: " + "、".join(MODULE_LABELS[key] for key in missing))
        return {key: copy.deepcopy(template["modules"][key]) for key in modules}
    raise TransferError("未知配置来源")


def _flatten(value, prefix="") -> dict:
    if isinstance(value, dict) and value:
        result = {}
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            result.update(_flatten(item, path))
        return result
    return {prefix or "配置": value}


def _display(value) -> str:
    if value is _MISSING:
        return "—"
    if isinstance(value, bool):
        return "启用" if value else "禁用"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if value is None:
        return "空"
    return str(value)


def _diff(before, after) -> tuple:
    old = _flatten(before)
    new = _flatten(after)
    changes = []
    for key in sorted(set(old) | set(new)):
        before_value = old.get(key, _MISSING)
        after_value = new.get(key, _MISSING)
        if before_value != after_value:
            changes.append({
                "item": key, "before": _display(before_value),
                "after": _display(after_value),
            })
    return changes[:MAX_CHANGES], len(changes)


def _list_changes(before: list, after: list) -> tuple:
    old, new = set(before), set(after)
    changes = [{"item": userid, "before": "不在名单中", "after": "新增"}
               for userid in sorted(new - old)]
    changes += [{"item": userid, "before": "在名单中", "after": "移除"}
                for userid in sorted(old - new)]
    return changes[:MAX_CHANGES], len(changes)


def preview_transfer(source_type: str, source_id: str, target_cluster: str,
                     modules: list, list_mode: str = "replace",
                     credential_id: str | None = None) -> dict:
    modules = _validate_modules(modules, allow_empty=bool(credential_id))
    if list_mode not in ("replace", "merge"):
        raise TransferError("名单应用方式不正确")
    if source_type == "save" and source_id == target_cluster and modules:
        raise TransferError("来源和目标存档相同")
    paths.resolve_cluster_dir(target_cluster)
    source = _source_modules(source_type, source_id, modules) if modules else {}
    target = _capture_cluster(target_cluster, modules) if modules else {}
    result = []
    total = 0
    for key in modules:
        after = source[key]
        if key in LIST_MODULES and list_mode == "merge":
            after = list(dict.fromkeys(target[key] + source[key]))
        if key in LIST_MODULES:
            changes, count = _list_changes(target[key], after)
        else:
            changes, count = _diff(target[key], after)
        total += count
        result.append({
            "key": key, "label": MODULE_LABELS[key], "changed": count > 0,
            "change_count": count, "changes": changes,
            "truncated": count > len(changes),
        })
    credential_state = None
    if credential_id:
        matches = [item for item in credentials.list_credentials() if item["id"] == credential_id]
        if not matches:
            raise TransferError("所选凭证不存在或已删除")
        token_path = os.path.join(paths.resolve_cluster_dir(target_cluster), "cluster_token.txt")
        try:
            stat = os.stat(token_path)
            token_version = (stat.st_ino, stat.st_mtime_ns)
        except FileNotFoundError:
            token_version = None
        credential_state = (matches[0]["updated_at"], token_version)
        configured = paths.has_token(paths.resolve_cluster_dir(target_cluster))
        result.append({
            "key": "credential", "label": "Klei Token", "changed": True,
            "change_count": 1, "truncated": False,
            "changes": [{
                "item": matches[0]["name"],
                "before": "已配置现有凭证" if configured else "尚未配置",
                "after": "应用所选凭证",
            }],
        })
        total += 1
    version = edits.revision(source_type, source_id, target_cluster, modules, list_mode,
                             credential_id, credential_state, source, target, result)
    return {"modules": result, "change_count": total, "revision": version}


def _apply_cluster_values(cluster: str, values: dict):
    path = os.path.join(paths.resolve_cluster_dir(cluster), "cluster.ini")
    ini = clusterini.read_ini(path)
    for flat_key, value in values.items():
        section, _, key = flat_key.partition(".")
        if (section, key) in CLUSTER_KEYS and isinstance(value, (str, int, float, bool)):
            ini.setdefault(section, {})[key] = str(value)
    paths.backup_config_file(path)
    clusterini.write_ini(path, ini)


def apply_transfer(source_type: str, source_id: str, target_cluster: str,
                   modules: list, list_mode: str = "replace",
                   credential_id: str | None = None) -> dict:
    modules = _validate_modules(modules, allow_empty=bool(credential_id))
    if list_mode not in ("replace", "merge"):
        raise TransferError("名单应用方式不正确")
    if source_type == "save" and source_id == target_cluster and modules:
        raise TransferError("来源和目标存档相同")
    paths.resolve_cluster_dir(target_cluster)
    source = _source_modules(source_type, source_id, modules) if modules else {}
    applied = []
    for key in modules:
        value = source[key]
        if key == "cluster":
            _apply_cluster_values(target_cluster, value)
        elif key.startswith("world_"):
            worldsettings.write_override(key[6:], value, target_cluster)
        elif key.startswith("mods_"):
            mods.replace_modoverrides(key[5:], value, target_cluster)
        else:
            ids = value
            if list_mode == "merge":
                ids = list(dict.fromkeys(players.read_list(key, target_cluster) + value))
            players.write_list(key, ids, target_cluster)
        applied.append(key)
    if credential_id:
        credentials.apply_credential(credential_id, target_cluster)
        applied.append("credential")
    return {
        "ok": True, "applied": applied,
        "restart_required": target_cluster == config.get("cluster_name"),
    }
