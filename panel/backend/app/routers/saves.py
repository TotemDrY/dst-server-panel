"""存档：列表、下载、上传、备份、回滚、删除（cluster 参数指定工作存档）。"""
import os
import tempfile

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .. import edits
from .. import deps
from ..dst import activation, paths, saves

router = APIRouter(prefix="/saves", tags=["saves"])


@router.get("/backups")
@edits.serialized
def list_backups(cluster: str = Query(None), deleted: bool = Query(False), all: bool = Query(False),
                 user=Depends(deps.require_permission("saves.view"))):
    if all:
        rows = saves.list_backups()
        existing = {row["dir"] for row in paths.list_local_clusters()}
        for row in rows:
            row["cluster_name"] = saves.backup_display_name(row["name"]) or row["cluster"]
            row["cluster_exists"] = bool(row["cluster"] and row["cluster"] in existing and not row["archived"])
        return {"backups": rows}
    if deleted:
        existing = {row["dir"] for row in paths.list_local_clusters()}
        rows = []
        for row in saves.list_backups():
            if not row["cluster"] or (not row["archived"] and row["cluster"] in existing):
                continue
            row["cluster_name"] = saves.backup_display_name(row["name"]) or row["cluster"]
            rows.append(row)
        return {"backups": rows, "deleted": True}
    try:
        cdir = paths.resolve_cluster_dir(cluster)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"backups": saves.list_backups(cluster),
            "cluster_exists": os.path.exists(os.path.join(cdir, "cluster.ini"))}


@router.get("/download")
def download(cluster: str = Query(None), user=Depends(deps.require_permission("saves.download"))):
    include_secrets = deps.has_permission(user, "saves.download_full")
    try:
        tmp = saves.export_current_zip(cluster, include_secrets=include_secrets)
    except saves.SaveError as e:
        raise HTTPException(status_code=400, detail=str(e))
    name = f"{cluster or paths.config.get('cluster_name')}_save.zip"
    return FileResponse(tmp, filename=name, media_type="application/zip",
                        background=BackgroundTask(os.remove, tmp))


@router.post("/backup-now")
@edits.serialized
def backup_now(cluster: str = Query(None), label: str = Query("manual"),
               user=Depends(deps.require_permission("saves.backup"))):
    try:
        name = saves.create_backup(label, cluster)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except saves.SaveError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"name": name}


@router.post("/upload")
async def upload(file: UploadFile, keep_token: bool = Form(True),
                 cluster: str = Form(None), user=Depends(deps.require_permission("saves.manage"))):
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="只支持 .zip 文件")
    fd, tmp = tempfile.mkstemp(suffix=".zip")
    try:
        size = 0
        with os.fdopen(fd, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 2 * 1024 ** 3:
                    raise HTTPException(status_code=413, detail="存档 zip 不能超过 2 GB")
                f.write(chunk)
        await run_in_threadpool(edits.serialized(saves.import_zip), tmp, keep_token, cluster)
        activation.mark(cluster or paths.config.get("cluster_name"), "整档替换")
    except saves.SaveError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        await file.close()
        os.unlink(tmp)
    return {"ok": True, "message": "存档已导入" + ("（保留了服务器 token）" if keep_token else "")}


@router.get("/backups/{name}/download")
def download_backup(name: str, user=Depends(deps.require_permission("saves.download"))):
    include_secrets = deps.has_permission(user, "saves.download_full")
    try:
        path = saves.export_backup_zip(name, include_secrets=include_secrets)
    except saves.SaveError as e:
        raise HTTPException(status_code=400, detail=str(e))
    background = None if include_secrets else BackgroundTask(os.remove, path)
    return FileResponse(path, filename=name, media_type="application/zip", background=background)


class RestoreBody(BaseModel):
    name: str
    cluster: str | None = None


@router.post("/restore")
@edits.serialized
def restore(body: RestoreBody, user=Depends(deps.require_permission("saves.manage"))):
    try:
        saves.restore_backup(body.name, body.cluster)
        activation.mark(body.cluster or paths.config.get("cluster_name"), "备份恢复")
    except saves.SaveError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "message": f"已恢复到 {body.name}，原存档已自动备份"}


@router.delete("/backups/{name}")
@edits.serialized
def delete(name: str, user=Depends(deps.require_permission("saves.manage"))):
    try:
        saves.delete_backup(name)
    except saves.SaveError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}


@router.delete("/cluster/{cluster}")
@edits.serialized
def delete_cluster(cluster: str, delete_backups: bool = Query(False),
                   user=Depends(deps.require_permission("saves.manage"))):
    try:
        result = saves.delete_cluster(cluster, delete_backups)
        activation.forget(cluster)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except saves.SaveError as e:
        raise HTTPException(status_code=400, detail=str(e))
    message = f"存档 {cluster} 已删除"
    if delete_backups:
        message += f"，已删除 {result['deleted_backups']} 份备份"
        if result["failed_backups"]:
            message += f"，{len(result['failed_backups'])} 份备份删除失败，可在已删除的世界中重试"
    elif result["backup_count"]:
        message += f"，{result['backup_count']} 份备份已保留在已删除的世界"
    if result["active_cluster"]:
        message += f"，开服目标已切换为 {result['active_cluster']}"
    return {"ok": True, "message": message, **result}
