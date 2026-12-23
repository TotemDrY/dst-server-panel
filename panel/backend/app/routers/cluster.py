"""集群配置（cluster.ini）、Klei token、面板设置。"""
import os
import re
import shutil
import time

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import edits
from .. import config, deps
from ..dst import activation, clusterini, paths

router = APIRouter(prefix="/cluster", tags=["cluster"])


def _resolve_cluster(name: str = None) -> str:
    try:
        return paths.resolve_cluster_dir(name)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# 允许通过面板编辑的 cluster.ini 字段: (section, key, 说明, 类型)
EDITABLE_FIELDS = [
    ("NETWORK", "cluster_name", "服务器名称", "str"),
    ("NETWORK", "cluster_description", "服务器简介", "str"),
    ("NETWORK", "cluster_password", "进入密码（留空为公开）", "str"),
    ("GAMEPLAY", "game_mode", "游戏模式", "select:survival,relaxed,wilderness,lightsout"),
    ("GAMEPLAY", "max_players", "最大玩家数", "int"),
    ("GAMEPLAY", "pvp", "PVP", "bool"),
    ("GAMEPLAY", "pause_when_empty", "无人时暂停", "bool"),
]


@router.get("/local")
def list_local(user=Depends(deps.current_user)):
    """本地存档列表（Klei 目录下所有集群），供各管理页按存档选择。"""
    return {"clusters": paths.list_local_clusters(),
            "active": config.get("cluster_name")}


class CreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    dir: str | None = Field(default=None, max_length=64)
    backup: str | None = Field(default=None, max_length=255)


@router.get("/restart-pending")
def restart_pending(user=Depends(deps.current_user)):
    return {"pending": activation.entries()}


@router.post("/create")
@edits.serialized
def create(body: CreateBody, user=Depends(deps.require_permission("saves.manage"))):
    directory = (body.dir or f"Cluster_{int(time.time())}").strip()
    display_name = body.name.strip()
    if not display_name:
        raise HTTPException(status_code=400, detail="存档名称不能为空")
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,64}", directory):
        raise HTTPException(status_code=400, detail="目录名只能包含字母、数字、下划线和连字符")
    if os.path.exists(os.path.join(config.KLEI_DIR, directory)):
        raise HTTPException(status_code=400, detail="该存档目录已存在")
    from ..dst import saves
    saves.archive_backups(directory)
    try:
        if body.backup:
            saves.create_from_backup(body.backup, directory, display_name)
        else:
            paths.ensure_cluster_skeleton(directory, display_name)
    except saves.SaveError as e:
        raise HTTPException(status_code=400, detail=str(e))
    activation.forget(directory)
    return {"ok": True, "dir": directory, "name": display_name, "from_backup": bool(body.backup)}


class ActivateBody(BaseModel):
    dir: str


@router.post("/activate")
@edits.serialized
def activate(body: ActivateBody, user=Depends(deps.require_permission("saves.activate"))):
    """把某个本地存档设为运行存档（下次开服生效），要求服务器已停止。"""
    from ..dst import mods, process
    try:
        target = paths.resolve_cluster_dir(body.dir)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if not os.path.exists(os.path.join(target, "cluster.ini")):
        raise HTTPException(status_code=400, detail="该目录不是有效存档（缺少 cluster.ini）")
    if process.restart_running():
        raise HTTPException(409, "分片启动中，请稍后再切换存档")
    running = [s for s in config.SHARDS if process.is_running(s)]
    if running:
        raise HTTPException(status_code=400,
                            detail=f"服务器正在运行（{', '.join(running)}），请先停止再切换运行存档")
    cfg = config.load_config()
    cfg["cluster_name"] = body.dir
    config.save_config(cfg)
    mods.regenerate_setup_file()
    return {"ok": True, "message": f"已设为开服存档 {body.dir}，启动服务器即生效"}


@router.get("/ini")
@edits.serialized
def get_ini(cluster: str = Query(None), user=Depends(deps.require_permission("settings.view"))):
    cdir = _resolve_cluster(cluster)
    if not os.path.exists(os.path.join(cdir, "cluster.ini")):
        if cluster is None:
            paths.ensure_cluster_skeleton()
        else:
            raise HTTPException(status_code=404, detail="该存档缺少 cluster.ini")
    ini = clusterini.read_ini(os.path.join(cdir, "cluster.ini"))
    is_admin = deps.has_permission(user, "settings.edit")
    password = ini.get("NETWORK", {}).get("cluster_password", "")
    fields = []
    for section, key, label, ftype in EDITABLE_FIELDS:
        value = ini.get(section, {}).get(key, "")
        if key == "cluster_password" and not is_admin:
            value = "********" if value else ""
        fields.append({"section": section, "key": key, "label": label,
                       "type": ftype, "value": value})
    return {"revision": edits.revision(cdir, ini), "fields": fields, "has_token": paths.has_token(cdir),
            "server_port": config.SHARD_PORTS["Master"],
            "has_password": bool(password),
            "connection_password": password if is_admin else ""}


class IniBody(BaseModel):
    values: dict
    cluster: str = Field(min_length=1)
    revision: str


@router.put("/ini")
@edits.serialized
def put_ini(body: IniBody, user=Depends(deps.require_permission("settings.edit"))):
    path = os.path.join(_resolve_cluster(body.cluster), "cluster.ini")
    ini = clusterini.read_ini(path)
    edits.check(body.revision, edits.revision(os.path.dirname(path), ini))
    allowed = {(s, k): t for s, k, _, t in EDITABLE_FIELDS}
    for flat_key, value in body.values.items():
        section, _, key = flat_key.partition(".")
        ftype = allowed.get((section, key))
        if ftype is None:
            continue
        value = str(value).strip()
        if "\r" in value or "\n" in value:
            raise HTTPException(status_code=400, detail=f"{key} 不能包含换行符")
        if ftype == "int":
            try:
                value = str(max(1, min(64, int(value))))
            except ValueError:
                raise HTTPException(status_code=400, detail=f"{key} 必须是数字")
        elif ftype == "bool":
            value = "true" if value.lower() in ("true", "1", "yes") else "false"
        ini.setdefault(section, {})[key] = value
    paths.backup_config_file(path)
    clusterini.write_ini(path, ini)
    revision = edits.revision(os.path.dirname(path), clusterini.read_ini(path))
    if revision != body.revision:
        activation.mark(body.cluster, "集群配置")
    return {"ok": True, "revision": revision, "message": "已保存，下次启动时生效"}


class TokenBody(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    cluster: str | None = None


@router.put("/token")
@edits.serialized
def put_token(body: TokenBody, user=Depends(deps.require_permission("settings.edit"))):
    if not body.token.strip().startswith("pds-g^"):
        raise HTTPException(status_code=400,
                            detail="token 格式不正确（应以 pds-g^ 开头），请到 Klei 官网复制")
    cdir = _resolve_cluster(body.cluster)
    token_file = os.path.join(cdir, "cluster_token.txt")
    previous = ""
    try:
        with open(token_file, encoding="utf-8") as f:
            previous = f.read().strip()
    except OSError:
        pass
    with open(token_file, "w", encoding="utf-8") as f:
        f.write(body.token.strip() + "\n")
    os.chmod(token_file, 0o600)
    if previous != body.token.strip():
        activation.mark(body.cluster or config.get("cluster_name"), "Klei Token")
    return {"ok": True}


@router.get("/panel")
def get_panel_config(user=Depends(deps.require_permission("settings.edit"))):
    return {"config": config.load_config()}


class PanelConfigBody(BaseModel):
    auto_start_shards: bool | None = None
    cluster_name: str | None = Field(default=None, min_length=1, max_length=64)


@router.put("/panel")
@edits.serialized
def put_panel_config(body: PanelConfigBody, user=Depends(deps.require_permission("settings.edit"))):
    cfg = config.load_config()
    if body.auto_start_shards is not None:
        cfg["auto_start_shards"] = body.auto_start_shards
    if body.cluster_name:
        new_name = body.cluster_name.strip()
        if new_name != cfg["cluster_name"]:
            try:
                paths.validate_cluster_name(new_name)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            from ..dst import process
            running = [s for s in config.SHARDS if process.is_running(s)]
            if running:
                raise HTTPException(status_code=400, detail="请先停止服务器再重命名开服存档")
            old_dir = paths.cluster_dir()
            new_dir = os.path.join(config.KLEI_DIR, new_name)
            if not os.path.isdir(old_dir):
                raise HTTPException(status_code=400, detail="原开服存档目录不存在")
            if os.path.exists(new_dir):
                raise HTTPException(status_code=400, detail="目标存档目录已存在")
            from ..dst import saves
            if process.restart_running():
                raise HTTPException(409, "分片启动中，请稍后再重命名")
            saves.archive_backups(new_name)
            try:
                shutil.move(old_dir, new_dir)
            except OSError as e:
                raise HTTPException(status_code=400, detail=f"迁移存档目录失败: {e}")
            previous_cluster = cfg["cluster_name"]
            pending = dict(cfg.get("restart_pending", {}))
            if previous_cluster in pending:
                pending[new_name] = pending.pop(previous_cluster)
                cfg["restart_pending"] = pending
            snapshots = dict(cfg.get("running_config_snapshots", {}))
            if previous_cluster in snapshots:
                snapshots[new_name] = snapshots.pop(previous_cluster)
                cfg["running_config_snapshots"] = snapshots
            cfg["cluster_name"] = new_name
            config.save_config(cfg)
            return {"ok": True, "message": "面板设置已保存（集群目录已迁移）"}
    config.save_config(cfg)
    return {"ok": True, "message": "面板设置已保存"}
