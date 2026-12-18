"""玩家管理 API。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import deps
from ..dst import players, process

router = APIRouter(prefix="/players", tags=["players"])


@router.get("/online")
def online(user=Depends(deps.require_permission("players.view"))):
    return {"players": players.online_players(),
            "master_running": process.is_running("Master")}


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
    userid: str


@router.post("/kick")
def kick(body: KickBanBody, user=Depends(deps.require_permission("players.manage"))):
    if not process.is_running("Master"):
        raise HTTPException(status_code=400, detail="服务器未在运行")
    try:
        out = players.kick(body.userid)
    except players.PlayerError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "output": out}


@router.post("/ban")
def ban(body: KickBanBody, user=Depends(deps.require_permission("players.manage"))):
    if not process.is_running("Master"):
        raise HTTPException(status_code=400, detail="服务器未在运行")
    try:
        out = players.ban(body.userid)
    except players.PlayerError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "output": out}


@router.get("/lists/{name}")
def get_list(name: str, user=Depends(deps.require_permission("players.view"))):
    try:
        return {"ids": players.read_list(name)}
    except players.PlayerError as e:
        raise HTTPException(status_code=404, detail=str(e))


class ListBody(BaseModel):
    ids: list[str]


@router.put("/lists/{name}")
def put_list(name: str, body: ListBody, user=Depends(deps.require_permission("players.manage"))):
    try:
        players.write_list(name, body.ids)
    except players.PlayerError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}
