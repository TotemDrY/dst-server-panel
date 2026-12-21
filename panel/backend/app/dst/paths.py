"""集群目录结构与骨架创建。"""
import os
import re
import secrets

from .. import config
from . import clusterini


def cluster_dir() -> str:
    return os.path.join(config.KLEI_DIR, config.get("cluster_name"))


def shard_dir(shard: str) -> str:
    return os.path.join(cluster_dir(), shard)


def token_path() -> str:
    return os.path.join(cluster_dir(), "cluster_token.txt")


def has_token(cdir: str = None) -> bool:
    path = token_path() if cdir is None else os.path.join(cdir, "cluster_token.txt")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return bool(f.read().strip())
    except OSError:
        return False


def read_token() -> str:
    try:
        with open(token_path(), "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def write_token(token: str):
    os.makedirs(cluster_dir(), exist_ok=True)
    with open(token_path(), "w", encoding="utf-8") as f:
        f.write(token.strip() + "\n")
    os.chmod(token_path(), 0o600)


def list_file_path(name: str, cluster: str = None) -> str:
    """whitelist.txt / blocklist.txt / adminlist.txt"""
    return os.path.join(resolve_cluster_dir(cluster), name)


def server_log(shard: str) -> str:
    return os.path.join(shard_dir(shard), "server_log.txt")


def worldgenoverride(shard: str) -> str:
    return os.path.join(shard_dir(shard), "worldgenoverride.lua")


def modoverrides(shard: str, cluster: str = None) -> str:
    return os.path.join(resolve_cluster_dir(cluster), shard, "modoverrides.lua")


def pid_file(shard: str) -> str:
    return os.path.join(config.DATA_DIR, f"dst_{shard}.pid")


def cluster_exists() -> bool:
    return os.path.isdir(cluster_dir()) and os.path.exists(
        os.path.join(cluster_dir(), "cluster.ini"))


def validate_cluster_name(name: str) -> str:
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{2,64}", name):
        raise ValueError("存档目录名须为 2~64 位字母、数字、下划线或连字符")
    return name


def resolve_cluster_dir(name: str = None) -> str:
    """按目录名解析集群目录（防路径穿越）；空则返回当前集群。"""
    if not name:
        return cluster_dir()
    validate_cluster_name(name)
    path = os.path.join(config.KLEI_DIR, name)
    if not os.path.isdir(path):
        raise ValueError(f"存档不存在: {name}")
    return path


def list_local_clusters() -> list:
    """扫描 Klei 目录下所有存档（含 cluster.ini 的目录）。"""
    from . import clusterini
    out = []
    active = config.get("cluster_name")
    if not os.path.isdir(config.KLEI_DIR):
        return out
    for entry in sorted(os.listdir(config.KLEI_DIR)):
        cdir = os.path.join(config.KLEI_DIR, entry)
        ini_path = os.path.join(cdir, "cluster.ini")
        if not os.path.isdir(cdir) or not os.path.exists(ini_path):
            continue
        ini = clusterini.read_ini(ini_path)
        shards = [s for s in config.SHARDS
                  if os.path.isdir(os.path.join(cdir, s))]
        has_session = any(
            os.path.isdir(os.path.join(cdir, s, "save", "session"))
            for s in shards)
        out.append({
            "dir": entry,
            "name": ini.get("NETWORK", {}).get("cluster_name", entry),
            "active": entry == active,
            "shards": shards,
            "has_session": has_session,
        })
    # 当前集群排最前
    out.sort(key=lambda c: not c["active"])
    return out


def ensure_cluster_skeleton(cluster: str = None, display_name: str = None):
    """创建最小可用集群结构（不覆盖已有文件）。"""
    if cluster is not None:
        validate_cluster_name(cluster)
    cdir = os.path.join(config.KLEI_DIR, cluster) if cluster else cluster_dir()
    if os.path.exists(os.path.join(cdir, "cluster.ini")):
        return
    os.makedirs(os.path.join(cdir, "Master"), exist_ok=True)
    os.makedirs(os.path.join(cdir, "Caves"), exist_ok=True)

    clusterini.write_ini(os.path.join(cdir, "cluster.ini"), {
        "GAMEPLAY": {
            "game_mode": "survival",
            "max_players": "6",
            "pvp": "false",
            "pause_when_empty": "true",
        },
        "NETWORK": {
            "cluster_name": display_name or cluster or config.get("cluster_name"),
            "cluster_description": "Managed by DST Web Panel",
            "cluster_password": "",
        },
        "SHARD": {
            "shard_enabled": "true",
            "cluster_key": secrets.token_hex(8),
        },
        "MISC": {
            "console_enabled": "true",
        },
    })

    for shard, is_master in (("Master", True), ("Caves", False)):
        shard_section = {
            "is_master": "true" if is_master else "false",
            "name": shard,
        }
        if not is_master:
            shard_section["master_ip"] = "127.0.0.1"
            shard_section["master_port"] = "10888"
        clusterini.write_ini(os.path.join(cdir, shard, "server.ini"), {
            "ACCOUNT": {"encode_user_path": "true"},
            "STEAM": {"steam_group_only": "false"},
            "NETWORK": {"server_port": str(config.SHARD_PORTS[shard])},
            "SHARD": shard_section,
        })
        # 当前版本格式：preset + overrides 平铺；洞穴用 DST_CAVE 预设（location=cave）
        preset = "SURVIVAL_TOGETHER" if is_master else "DST_CAVE"
        wgo = os.path.join(cdir, shard, "worldgenoverride.lua")
        if not os.path.exists(wgo):
            with open(wgo, "w", encoding="utf-8") as f:
                f.write('return {\n    override_enabled = true,\n'
                        f'    preset = "{preset}",\n'
                        '    overrides = {},\n}\n')
        mo = os.path.join(cdir, shard, "modoverrides.lua")
        if not os.path.exists(mo):
            with open(mo, "w", encoding="utf-8") as f:
                f.write("return {}\n")


def backup_config_file(path: str):
    """修改前把原文件复制到 config_backups，按时间戳命名。"""
    import shutil
    import time
    if not os.path.exists(path):
        return
    rel = os.path.relpath(path, config.KLEI_DIR).replace(os.sep, "__")
    dst = os.path.join(config.CONFIG_BAK_DIR, f"{time.strftime('%Y%m%d_%H%M%S')}_{time.time_ns()}__{rel}")
    shutil.copy2(path, dst)
