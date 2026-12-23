"""面板全局配置与路径常量。"""
import json
import os
import threading

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # panel/backend
PANEL_DIR = os.path.dirname(BASE_DIR)                                    # panel
ROOT_DIR = os.path.dirname(PANEL_DIR)                                    # dst-server

DATA_DIR = os.path.join(PANEL_DIR, "data")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")          # 存档 zip 存放
CONFIG_BAK_DIR = os.path.join(DATA_DIR, "config_backups")  # 配置文件修改前备份
DB_PATH = os.path.join(DATA_DIR, "panel.db")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
CATALOG_PATH = os.path.join(DATA_DIR, "settings_catalog.json")
PLAYER_NOTES_PATH = os.path.join(DATA_DIR, "player_notes.json")
CREDENTIALS_PATH = os.path.join(DATA_DIR, "credentials.json")
TEMPLATE_DIR = os.path.join(DATA_DIR, "config_templates")

STEAMCMD = os.path.join(ROOT_DIR, "steamcmd", "steamcmd.sh")
DST_INSTALL_DIR = os.path.join(ROOT_DIR, "dst")
SERVER_BIN = os.path.join(DST_INSTALL_DIR, "bin64", "dontstarve_dedicated_server_nullrenderer_x64")
GAME_SCRIPTS_DIR = os.path.join(DST_INSTALL_DIR, "data", "scripts")
GAME_MODS_DIR = os.path.join(DST_INSTALL_DIR, "mods")
UGC_MODS_DIR = os.path.join(DST_INSTALL_DIR, "ugc_mods")
STEAM_WORKSHOP_DIR = os.path.expanduser(
    os.path.join("~", "Steam", "steamapps", "workshop", "content", "322330"))

KLEI_DIR = os.path.expanduser(os.path.join("~", ".klei", "DoNotStarveTogether"))

FRONTEND_DIST = os.path.join(PANEL_DIR, "frontend", "dist")

SHARDS = ("Master", "Caves")
SHARD_PORTS = {"Master": 10999, "Caves": 10998}

_lock = threading.Lock()
_config_cache = None

DEFAULT_CONFIG = {
    "cluster_name": "DSTPanel",
    "auto_start_shards": False,   # 面板启动时自动拉起游戏分片
    "metrics_interval": 30,       # 资源采样间隔（秒）
    "metrics_retention_hours": 48,
    "schedule_restart_enabled": False,
    "schedule_restart_time": "04:00",
    "schedule_restart_notice_minutes": 5,
    "schedule_restart_last_date": "",
    "schedule_restart_notice_date": "",
    "restart_pending": {},
    "running_config_snapshots": {},
}


def ensure_dirs():
    for d in (DATA_DIR, BACKUP_DIR, CONFIG_BAK_DIR, TEMPLATE_DIR, KLEI_DIR):
        os.makedirs(d, exist_ok=True)


def load_config() -> dict:
    global _config_cache
    with _lock:
        if _config_cache is None:
            ensure_dirs()
            cfg = dict(DEFAULT_CONFIG)
            if os.path.exists(CONFIG_PATH):
                try:
                    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                        cfg.update(json.load(f))
                except (json.JSONDecodeError, OSError):
                    pass
            _config_cache = cfg
        return dict(_config_cache)


def save_config(cfg: dict):
    global _config_cache
    with _lock:
        ensure_dirs()
        merged = dict(DEFAULT_CONFIG)
        merged.update(cfg)
        tmp_path = CONFIG_PATH + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, CONFIG_PATH)
        _config_cache = merged


def get(key, default=None):
    return load_config().get(key, default)
