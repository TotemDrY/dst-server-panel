"""面板权限目录与默认分组。"""

PERMISSIONS = [
    {"key": "dashboard.view", "label": "查看运行状态", "category": "运行"},
    {"key": "server.control", "label": "启动、停止与重启", "category": "运行"},
    {"key": "server.update", "label": "更新游戏与完整性检查", "category": "运行"},
    {"key": "console.execute", "label": "控制台与快捷指令", "category": "运行"},
    {"key": "players.view", "label": "查看玩家与名单", "category": "玩家"},
    {"key": "players.manage", "label": "管理玩家与名单", "category": "玩家"},
    {"key": "world.view", "label": "查看世界设置", "category": "配置"},
    {"key": "world.edit", "label": "修改世界设置", "category": "配置"},
    {"key": "mods.view", "label": "查看模组与工坊信息", "category": "配置"},
    {"key": "mods.edit", "label": "管理模组与配置", "category": "配置"},
    {"key": "settings.view", "label": "查看服务器设置", "category": "配置"},
    {"key": "settings.edit", "label": "修改服务器设置与凭证", "category": "配置"},
    {"key": "saves.view", "label": "查看存档与备份", "category": "存档"},
    {"key": "saves.download", "label": "下载脱敏存档", "category": "存档"},
    {"key": "saves.download_full", "label": "下载完整存档（含凭证）", "category": "存档"},
    {"key": "saves.backup", "label": "创建面板备份", "category": "存档"},
    {"key": "saves.activate", "label": "切换开服存档", "category": "存档"},
    {"key": "saves.manage", "label": "上传、恢复与删除存档", "category": "存档"},
    {"key": "users.manage", "label": "管理用户与分组", "category": "后台"},
]

ALL_PERMISSIONS = frozenset(row["key"] for row in PERMISSIONS)
VIEW_PERMISSIONS = frozenset({
    "dashboard.view", "players.view", "world.view", "mods.view", "settings.view", "saves.view",
})
OPERATOR_PERMISSIONS = VIEW_PERMISSIONS | {
    "server.control", "console.execute", "players.manage", "saves.download",
    "saves.backup", "saves.activate",
}
DEFAULT_GROUPS = [
    ("admin", "服务器", 1, ALL_PERMISSIONS, 1),
    ("operator", "操作员", 2, OPERATOR_PERMISSIONS, 0),
    ("viewer", "查看者", 3, VIEW_PERMISSIONS, 0),
]


def normalize_permissions(values) -> list[str]:
    if not isinstance(values, (list, tuple, set, frozenset)):
        raise ValueError("权限列表格式不正确")
    permissions = sorted(set(values))
    unknown = [key for key in permissions if key not in ALL_PERMISSIONS]
    if unknown:
        raise ValueError(f"未知权限: {', '.join(unknown)}")
    if not permissions:
        raise ValueError("每个分组至少需要一项权限")
    return permissions
