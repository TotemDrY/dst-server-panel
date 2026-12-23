"""世界设置（settings，不含生成设置 worldgen）API。

设置按存档（集群目录）组织：可通过 cluster 参数指定 Klei 目录下的
任意本地存档，默认为面板当前管理的集群。
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import edits
from .. import config, deps
from ..dst import activation, catalog as catalog_service, paths, worldsettings

router = APIRouter(prefix="/worldsettings", tags=["worldsettings"])


def _check_shard(shard: str):
    if shard not in config.SHARDS:
        raise HTTPException(status_code=400, detail="未知分片")


def _check_cluster(cluster: str):
    try:
        paths.resolve_cluster_dir(cluster)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/clusters")
def list_clusters(user=Depends(deps.require_permission("world.view"))):
    """本地存档列表（Klei 目录下所有集群）。"""
    return {"clusters": paths.list_local_clusters(),
            "active": config.get("cluster_name")}


@router.get("/catalog")
def catalog(shard: str = Query("Master"), user=Depends(deps.require_permission("world.view"))):
    _check_shard(shard)
    try:
        catalog_service.ensure_current()
    except RuntimeError:
        pass
    data = worldsettings.load_catalog().get(shard, {"groups": []})
    data["_status"] = catalog_service.status()
    return data


@router.get("")
@edits.serialized
def get_settings(shard: str = Query("Master"), cluster: str = Query(None),
                 user=Depends(deps.require_permission("world.view"))):
    _check_shard(shard)
    _check_cluster(cluster)
    try:
        data = worldsettings.get_effective_settings(shard, cluster)
        data["revision"] = edits.revision(paths.resolve_cluster_dir(cluster), shard, data)
        return data
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))


class UpdateBody(BaseModel):
    shard: str
    settings: dict
    cluster: str
    revision: str


@router.put("")
@edits.serialized
def update_settings(body: UpdateBody, user=Depends(deps.require_permission("world.edit"))):
    _check_shard(body.shard)
    _check_cluster(body.cluster)
    try:
        edits.check(body.revision, get_settings(body.shard, body.cluster, user)["revision"])
        worldsettings.update_settings(body.shard, body.settings, body.cluster)
        revision = get_settings(body.shard, body.cluster, user)["revision"]
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    activation.mark(body.cluster, "世界设置")
    if body.cluster and body.cluster != config.get("cluster_name"):
        return {"ok": True, "revision": revision, "message": "设置已保存，该存档下次开服时生效"}
    return {"ok": True, "revision": revision, "message": "设置已保存，重启服务器后生效"}
