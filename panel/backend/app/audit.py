"""简易运维记录：记录已登录用户发起的写操作，不保存请求内容。"""
import time

from . import db


_ACTIONS = {
    ("POST", "/api/server/start"): "启动服务器",
    ("POST", "/api/server/stop"): "停止服务器",
    ("POST", "/api/server/restart"): "重启服务器",
    ("POST", "/api/server/update"): "安装、更新或检查游戏文件",
    ("POST", "/api/server/version/check"): "检查游戏版本",
    ("POST", "/api/server/schedule"): "保存定时重启",
    ("PUT", "/api/server/schedule"): "保存定时重启",
    ("POST", "/api/console/exec"): "执行 Lua 指令",
    ("POST", "/api/console/preset"): "执行控制台快捷操作",
    ("POST", "/api/players/kick"): "踢出玩家",
    ("POST", "/api/players/ban"): "封禁玩家",
    ("PUT", "/api/players/notes"): "修改玩家备注",
    ("PUT", "/api/worldsettings"): "修改世界设置",
    ("POST", "/api/mods/add"): "添加 Mod",
    ("POST", "/api/mods/remove"): "移除 Mod",
    ("POST", "/api/mods/import"): "导入 Mod 配置",
    ("POST", "/api/mods/sync"): "同步双分片 Mod 配置",
    ("PUT", "/api/mods/config"): "修改 Mod 配置",
    ("POST", "/api/mods/enabled"): "修改 Mod 启停",
    ("PUT", "/api/mods/enabled"): "批量修改 Mod 启停",
    ("POST", "/api/cluster/create"): "新建存档",
    ("POST", "/api/cluster/activate"): "切换开服存档",
    ("PUT", "/api/cluster/ini"): "修改集群配置",
    ("PUT", "/api/cluster/token"): "修改 Klei Token",
    ("PUT", "/api/cluster/panel"): "修改面板设置",
    ("POST", "/api/saves/backup-now"): "创建存档备份",
    ("POST", "/api/saves/upload"): "上传替换存档",
    ("POST", "/api/saves/restore"): "恢复存档备份",
    ("POST", "/api/migration/apply"): "应用配置迁移",
    ("POST", "/api/templates/import"): "导入配置模板",
    ("POST", "/api/users/transfer-owner"): "转让服务器身份",
    ("POST", "/api/auth/change_password"): "修改登录密码",
}

_PREFIX_ACTIONS = [
    ("/api/players/lists/", "修改玩家名单"),
    ("/api/saves/backups/", "删除存档备份"),
    ("/api/saves/cluster/", "删除存档"),
    ("/api/console/shortcuts", "维护控制台快捷按钮"),
    ("/api/credentials", "维护 Klei 凭证库"),
    ("/api/templates/", "删除配置模板"),
    ("/api/users/groups", "维护权限分组"),
    ("/api/users/", "维护面板用户"),
]


def action_name(method: str, path: str) -> str:
    action = _ACTIONS.get((method, path))
    if action:
        return action
    for prefix, label in _PREFIX_ACTIONS:
        if path.startswith(prefix):
            return label
    return "其他写操作"


def record(username: str, action: str, method: str = "SYSTEM", path: str = "", status_code: int = 200):
    db.execute(
        "INSERT INTO audit_logs(ts, username, action, method, path, status_code) VALUES(?,?,?,?,?,?)",
        (time.time(), username or "系统", action, method, path, status_code))


def recent(limit: int = 100) -> list:
    rows = db.query(
        "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,))
    return [{"id": row["id"], "ts": row["ts"], "username": row["username"],
             "action": row["action"], "method": row["method"], "path": row["path"],
             "status_code": row["status_code"], "success": row["status_code"] < 400}
            for row in rows]
