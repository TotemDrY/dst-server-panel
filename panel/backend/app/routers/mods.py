"""Mod 管理 API（按存档组织，cluster 参数指定 Klei 目录下的本地存档）。"""
import os

from starlette.concurrency import run_in_threadpool

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import edits
from .. import config, deps
from ..dst import activation, mods, paths, workshop

router = APIRouter(prefix="/mods", tags=["mods"])


def _check_shard(shard: str):
    if shard not in config.SHARDS:
        raise HTTPException(status_code=400, detail="未知分片")


def _check_cluster(cluster: str):
    try:
        paths.resolve_cluster_dir(cluster)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("")
def list_mods(shard: str = Query("Master"), cluster: str = Query(None),
              user=Depends(deps.require_permission("mods.view"))):
    _check_shard(shard)
    _check_cluster(cluster)
    try:
        return {"mods": mods.list_mods(shard, cluster)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取 modoverrides 失败: {e}")


@router.post("/import")
async def import_mods(shard: str = Form(...), cluster: str = Form(None),
                      file: UploadFile = None, user=Depends(deps.require_permission("mods.edit"))):
    """上传本地 modoverrides.lua，一键导入该存档分片的 Mod 配置。"""
    _check_shard(shard)
    _check_cluster(cluster)
    if file is None or not file.filename:
        raise HTTPException(status_code=400, detail="请选择要上传的 modoverrides.lua 文件")
    content = await file.read()
    try:
        summary = await run_in_threadpool(edits.serialized(mods.import_modoverrides), shard, content, cluster)
    except mods.ModError as e:
        raise HTTPException(status_code=400, detail=str(e))
    activation.mark(cluster or config.get("cluster_name"), "Mod 配置")
    return {"ok": True, **summary}


@router.get("/export")
def export_mods(shard: str = Query("Master"), cluster: str = Query(None),
                user=Depends(deps.require_permission("mods.view"))):
    """导出当前分片的 modoverrides.lua。"""
    _check_shard(shard)
    _check_cluster(cluster)
    path = paths.modoverrides(shard, cluster)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="该分片还没有 Mod 配置文件")
    return FileResponse(path, filename=f"modoverrides_{shard}.lua",
                        media_type="application/octet-stream")


class AddBody(BaseModel):
    shard: str
    workshop_id: str
    cluster: str | None = None


@router.post("/add")
@edits.serialized
def add(body: AddBody, user=Depends(deps.require_permission("mods.edit"))):
    _check_shard(body.shard)
    _check_cluster(body.cluster)
    try:
        mods.add_mod(body.shard, body.workshop_id, body.cluster)
    except mods.ModError as e:
        raise HTTPException(status_code=400, detail=str(e))
    activation.mark(body.cluster or config.get("cluster_name"), "Mod 列表")
    return {"ok": True, "message": "已添加，服务器下次启动时自动下载"}


class RemoveBody(BaseModel):
    shard: str
    workshop_id: str
    cluster: str | None = None


@router.post("/remove")
@edits.serialized
def remove(body: RemoveBody, user=Depends(deps.require_permission("mods.edit"))):
    _check_shard(body.shard)
    _check_cluster(body.cluster)
    try:
        mods.remove_mod(body.shard, body.workshop_id, body.cluster)
    except mods.ModError as e:
        raise HTTPException(status_code=400, detail=str(e))
    activation.mark(body.cluster or config.get("cluster_name"), "Mod 列表")
    return {"ok": True}


class EnabledBody(BaseModel):
    shard: str
    workshop_id: str
    enabled: bool
    cluster: str | None = None


@router.post("/enabled")
@edits.serialized
def set_enabled(body: EnabledBody, user=Depends(deps.require_permission("mods.edit"))):
    _check_shard(body.shard)
    _check_cluster(body.cluster)
    try:
        mods.set_enabled(body.shard, body.workshop_id, body.enabled, body.cluster)
    except mods.ModError as e:
        raise HTTPException(status_code=400, detail=str(e))
    activation.mark(body.cluster or config.get("cluster_name"), "Mod 启停")
    return {"ok": True}


class EnabledStatesBody(BaseModel):
    shard: str
    states: dict[str, bool]
    cluster: str | None = None


@router.put("/enabled")
@edits.serialized
def set_enabled_states(body: EnabledStatesBody, user=Depends(deps.require_permission("mods.edit"))):
    _check_shard(body.shard)
    _check_cluster(body.cluster)
    try:
        changed = mods.set_enabled_states(body.shard, body.states, body.cluster)
    except mods.ModError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if changed:
        activation.mark(body.cluster or config.get("cluster_name"), "Mod 启停")
    return {"ok": True, "changed": changed}


class SyncBody(BaseModel):
    source: str
    target: str
    cluster: str | None = None


@router.post("/sync")
@edits.serialized
def sync(body: SyncBody, user=Depends(deps.require_permission("mods.edit"))):
    _check_shard(body.source)
    _check_shard(body.target)
    _check_cluster(body.cluster)
    try:
        total = mods.sync_modoverrides(body.source, body.target, body.cluster)
    except mods.ModError as e:
        raise HTTPException(status_code=400, detail=str(e))
    activation.mark(body.cluster or config.get("cluster_name"), "Mod 配置")
    return {"ok": True, "total": total, "message": f"已同步到 {body.target}"}


@router.get("/meta")
def meta(workshop_id: str, user=Depends(deps.require_permission("mods.view"))):
    try:
        wid = mods.normalize_workshop_id(workshop_id)
    except mods.ModError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return mods.get_mod_meta(wid)


@router.get("/workshop")
def workshop_details(ids: str = Query(..., min_length=1, max_length=2000),
                     refresh: bool = Query(False), user=Depends(deps.require_permission("mods.view"))):
    if refresh and not deps.has_permission(user, "mods.edit"):
        raise HTTPException(status_code=403, detail="当前分组没有刷新工坊信息权限")
    try:
        workshop_ids = list(dict.fromkeys(
            mods.normalize_workshop_id(value) for value in ids.split(",") if value.strip()))
        return workshop.get_details(workshop_ids, refresh=refresh)
    except (mods.ModError, workshop.WorkshopError) as e:
        raise HTTPException(status_code=400, detail=str(e))


class ConfigBody(BaseModel):
    shard: str
    workshop_id: str
    config: dict
    cluster: str | None = None


@router.put("/config")
@edits.serialized
def update_config(body: ConfigBody, user=Depends(deps.require_permission("mods.edit"))):
    _check_shard(body.shard)
    _check_cluster(body.cluster)
    try:
        mods.update_config(body.shard, body.workshop_id, body.config, body.cluster)
    except mods.ModError as e:
        raise HTTPException(status_code=400, detail=str(e))
    activation.mark(body.cluster or config.get("cluster_name"), "Mod 配置")
    return {"ok": True, "message": "Mod 配置已保存，重启服务器后生效"}
