"""玩家管理 API。"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import edits
from .. import config, deps
from ..dst import players, process

router = APIRouter(prefix="/players", tags=["players"])


@router.get("/online")
def online(user=Depends(deps.require_permission("players.view"))):
    cluster = config.get("cluster_name")
    rows = players.online_players()
    players.record_online(cluster, rows)
    return {"players": rows, "master_running": process.is_running("Master")}


@router.get("/history")
def history(query: str = Query("", max_length=100),
            user=Depends(deps.require_permission("players.view"))):
    cluster = config.get("cluster_name")
    rows = players.history(cluster, query)
    online_ids = {row["userid"] for row in players.online_players()}
    for row in rows:
        row["online"] = row["userid"] in online_ids
    return {"players": rows, "cluster": cluster, "master_running": process.is_running("Master")}


@router.get("/notes")
def notes(user=Depends(deps.require_permission("players.view"))):
    return {"notes": players.get_notes()}


class NoteBody(BaseModel):
    userid: str
    note: str = Field(max_length=100)


@router.put("/notes")
def set_note(body: NoteBody, user=Depends(deps.require_permission("players.manage"))):
    try:
        players.set_note(body.userid, body.note)
    except players.PlayerError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}


class KickBanBody(BaseModel):
    cluster: str
    userid: str


@router.post("/kick")
@edits.serialized
def kick(body: KickBanBody, user=Depends(deps.require_permission("players.manage"))):
    edits.require_active(body.cluster)
    if not process.is_running("Master"):
        raise HTTPException(status_code=400, detail="服务器未在运行")
    try:
        out = players.kick(body.userid)
    except players.PlayerError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "output": out}


@router.post("/ban")
@edits.serialized
def ban(body: KickBanBody, user=Depends(deps.require_permission("players.manage"))):
    edits.require_active(body.cluster)
    if not process.is_running("Master"):
        raise HTTPException(status_code=400, detail="服务器未在运行")
    try:
        out = players.ban(body.userid)
    except players.PlayerError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "output": out}


@router.get("/lists/{name}")
@edits.serialized
def get_list(name: str, user=Depends(deps.require_permission("players.view"))):
    try:
        cluster = config.get("cluster_name")
        ids = players.read_list(name, cluster)
        return {"cluster": cluster, "ids": ids, "revision": edits.revision(cluster, name, ids)}
    except players.PlayerError as e:
        raise HTTPException(status_code=404, detail=str(e))


class ListBody(BaseModel):
    ids: list[str]
    cluster: str
    revision: str


@router.put("/lists/{name}")
@edits.serialized
def put_list(name: str, body: ListBody, user=Depends(deps.require_permission("players.manage"))):
    try:
        edits.require_active(body.cluster)
        current = players.read_list(name, body.cluster)
        edits.check(body.revision, edits.revision(body.cluster, name, current))
        players.write_list(name, body.ids, body.cluster)
        return get_list(name, user)
    except players.PlayerError as e:
        raise HTTPException(status_code=400, detail=str(e))
