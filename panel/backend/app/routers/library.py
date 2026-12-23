"""全局凭证库、配置模板与跨存档配置迁移 API。"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import edits
from .. import config, deps
from ..dst import activation, credentials, luaparse, process, transfer

router = APIRouter(tags=["library"])


class CredentialBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    token: str = Field(min_length=10, max_length=500)
    note: str = Field(default="", max_length=200)


class CredentialUpdateBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=200)


class CredentialApplyBody(BaseModel):
    cluster: str


@router.get("/credentials")
def list_credentials(user=Depends(deps.require_permission("settings.edit"))):
    return {"credentials": credentials.list_credentials()}


@router.post("/credentials", status_code=201)
def create_credential(body: CredentialBody,
                      user=Depends(deps.require_permission("settings.edit"))):
    return {"credential": credentials.create_credential(body.name, body.token, body.note)}


@router.put("/credentials/{credential_id}")
@edits.serialized
def update_credential(credential_id: str, body: CredentialUpdateBody,
                      user=Depends(deps.require_permission("settings.edit"))):
    return {"credential": credentials.update_credential(credential_id, body.name, body.note)}


@router.delete("/credentials/{credential_id}")
@edits.serialized
def delete_credential(credential_id: str,
                      user=Depends(deps.require_permission("settings.edit"))):
    credentials.delete_credential(credential_id)
    return {"ok": True}


@router.post("/credentials/{credential_id}/apply")
@edits.serialized
def apply_credential(credential_id: str, body: CredentialApplyBody,
                     user=Depends(deps.require_permission("settings.edit"))):
    try:
        result = credentials.apply_credential(credential_id, body.cluster)
        activation.mark(body.cluster, "Klei Token")
        return result
    except ValueError as e:
        raise credentials.CredentialError(str(e))


class TemplateBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    source_cluster: str
    modules: list[str]


class TransferBody(BaseModel):
    source_type: Literal["save", "template"]
    source_id: str
    target_cluster: str
    modules: list[str] = Field(default_factory=list)
    list_mode: Literal["replace", "merge"] = "replace"
    credential_id: str | None = None


class ApplyBody(TransferBody):
    revision: str


def _check_credential_permission(user, credential_id):
    if credential_id and not deps.has_permission(user, "settings.edit"):
        raise HTTPException(status_code=403, detail="应用凭证需要服务器设置编辑权限")


def _transfer_call(func, *args):
    try:
        return func(*args)
    except transfer.TransferError:
        raise
    except (ValueError, OSError, luaparse.LuaParseError) as e:
        raise transfer.TransferError(str(e))


@router.get("/templates")
def list_templates(user=Depends(deps.require_permission("saves.view"))):
    return {"templates": transfer.list_templates()}


@router.post("/templates", status_code=201)
def create_template(body: TemplateBody,
                    user=Depends(deps.require_permission("saves.manage"))):
    return {"template": _transfer_call(
        transfer.create_template, body.name, body.source_cluster, body.modules)}


@router.delete("/templates/{template_id}")
@edits.serialized
def delete_template(template_id: str,
                    user=Depends(deps.require_permission("saves.manage"))):
    _transfer_call(transfer.delete_template, template_id)
    return {"ok": True}


@router.get("/templates/{template_id}/export")
def export_template(template_id: str,
                    user=Depends(deps.require_permission("saves.view"))):
    path, filename = _transfer_call(transfer.template_export, template_id)
    return FileResponse(path, filename=filename, media_type="application/json")


@router.post("/templates/import", status_code=201)
async def import_template(file: UploadFile,
                          user=Depends(deps.require_permission("saves.manage"))):
    content = await file.read(transfer.MAX_TEMPLATE_SIZE + 1)
    return {"template": _transfer_call(transfer.import_template, content)}


@router.post("/migration/preview")
@edits.serialized
def preview_migration(body: TransferBody,
                      user=Depends(deps.require_permission("saves.view"))):
    _check_credential_permission(user, body.credential_id)
    result = _transfer_call(
        transfer.preview_transfer, body.source_type, body.source_id,
        body.target_cluster, body.modules, body.list_mode, body.credential_id)
    result["active"] = config.get("cluster_name")
    result["running"] = (body.target_cluster == result["active"] and
                         all(process.is_running(shard) for shard in config.SHARDS))
    result["revision"] = edits.revision(result["revision"], result["active"], result["running"])
    return result


@router.post("/migration/apply")
@edits.serialized
def apply_migration(body: ApplyBody,
                    user=Depends(deps.require_permission("saves.manage"))):
    _check_credential_permission(user, body.credential_id)
    edits.check(body.revision, preview_migration(body, user)["revision"])
    result = _transfer_call(
        transfer.apply_transfer, body.source_type, body.source_id,
        body.target_cluster, body.modules, body.list_mode, body.credential_id)
    restart_modules = {"cluster", "world_Master", "world_Caves", "mods_Master", "mods_Caves"}
    if restart_modules.intersection(body.modules) or body.credential_id:
        activation.mark(body.target_cluster, "配置迁移")
    return result
