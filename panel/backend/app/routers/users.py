"""用户、分组权限与唯一服务器管理。"""
import json
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import db, deps, permissions, security

router = APIRouter(prefix="/users", tags=["users"],
                   dependencies=[Depends(deps.require_permission("users.manage"))])


def _group(group_id: int):
    row = db.query_one("SELECT * FROM groups WHERE id=?", (group_id,))
    if not row:
        raise HTTPException(status_code=404, detail="分组不存在")
    return row


def _group_dict(row):
    return {"id": row["id"], "role": row["role"], "name": row["name"], "level": row["level"],
            "permissions": json.loads(row["permissions"]), "is_system": bool(row["is_system"]),
            "user_count": row["user_count"] if "user_count" in row.keys() else 0}


def _user_dict(row):
    return {"id": row["id"], "username": row["username"], "role": row["group_role"],
            "role_name": row["role_name"], "group_id": row["group_id"], "level": row["level"],
            "must_change_password": bool(row["must_change_password"]), "created_at": row["created_at"]}


def _validate_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="分组名称不能为空")
    duplicate = db.query_one("SELECT id FROM groups WHERE name=? COLLATE NOCASE", (name,))
    return name


@router.get("")
def list_users():
    rows = db.query(
        "SELECT u.*, g.role AS group_role, g.name AS role_name, g.level "
        "FROM users u JOIN groups g ON g.id=u.group_id ORDER BY u.id")
    return {"users": [_user_dict(row) for row in rows]}


@router.get("/groups")
def list_groups():
    rows = db.query(
        "SELECT g.*, COUNT(u.id) AS user_count FROM groups g "
        "LEFT JOIN users u ON u.group_id=g.id GROUP BY g.id ORDER BY g.level")
    return {"groups": [_group_dict(row) for row in rows],
            "permission_catalog": permissions.PERMISSIONS, "max_groups": 5}


class GroupCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=20)
    permissions: list[str]


@router.post("/groups")
def create_group(body: GroupCreateBody):
    name = _validate_name(body.name)
    try:
        perms = permissions.normalize_permissions(body.permissions)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if db.query_one("SELECT COUNT(*) AS count FROM groups")["count"] >= 5:
        raise HTTPException(status_code=400, detail="最多只能创建 5 个分组")
    levels = {row["level"] for row in db.query("SELECT level FROM groups")}
    level = next((value for value in range(1, 6) if value not in levels), None)
    if level is None:
        raise HTTPException(status_code=400, detail="最多只能创建 5 个分组")
    role = "custom_" + secrets.token_hex(8)
    try:
        group_id = db.execute("INSERT INTO groups(role, name, level, permissions, is_system) VALUES(?,?,?,?,0)",
                              (role, name, level, json.dumps(perms)))
    except Exception as e:
        if "UNIQUE" in str(e):
            raise HTTPException(status_code=400, detail="分组名称已存在")
        raise
    return {"group": _group_dict(_group(group_id))}


class GroupUpdateBody(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=20)
    permissions: list[str] | None = None


@router.patch("/groups/{group_id}")
def update_group(group_id: int, body: GroupUpdateBody, me=Depends(deps.current_user)):
    group = _group(group_id)
    if group["is_system"]:
        if me["role"] != "admin":
            raise HTTPException(status_code=403, detail="只有服务器可以修改服务器分组名称")
        if body.permissions is not None:
            raise HTTPException(status_code=400, detail="服务器固定拥有全部权限，不能修改")
    if body.name is not None:
        name = _validate_name(body.name)
        duplicate = db.query_one("SELECT id FROM groups WHERE name=? COLLATE NOCASE AND id!=?",
                                 (name, group_id))
        if duplicate:
            raise HTTPException(status_code=400, detail="分组名称已存在")
        db.execute("UPDATE groups SET name=? WHERE id=?", (name, group_id))
    if body.permissions is not None:
        try:
            perms = permissions.normalize_permissions(body.permissions)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        db.execute("UPDATE groups SET permissions=? WHERE id=?", (json.dumps(perms), group_id))
    return {"group": _group_dict(_group(group_id))}


@router.delete("/groups/{group_id}")
def delete_group(group_id: int):
    group = _group(group_id)
    if group["is_system"]:
        raise HTTPException(status_code=400, detail="服务器分组不能删除")
    if db.query_one("SELECT COUNT(*) AS count FROM users WHERE group_id=?", (group_id,))["count"]:
        raise HTTPException(status_code=400, detail="分组内仍有用户，请先调整这些用户的分组")
    db.execute("DELETE FROM groups WHERE id=?", (group_id,))
    return {"ok": True}


class CreateUserBody(BaseModel):
    username: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_\-]+$")
    password: str = Field(min_length=8, max_length=128)
    group_id: int


@router.post("")
def create_user(body: CreateUserBody):
    group = _group(body.group_id)
    if group["role"] == "admin":
        raise HTTPException(status_code=400, detail="服务器身份只能通过转让产生")
    if db.query_one("SELECT id FROM users WHERE username=?", (body.username,)):
        raise HTTPException(status_code=400, detail="用户名已存在")
    uid = db.execute(
        "INSERT INTO users(username, password_hash, role, group_id, must_change_password, created_at) "
        "VALUES(?,?,?,?,1,?)",
        (body.username, security.hash_password(body.password), "viewer", body.group_id, time.time()))
    return {"id": uid}


class UpdateUserBody(BaseModel):
    group_id: int | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


@router.patch("/{user_id}")
def update_user(user_id: int, body: UpdateUserBody, me=Depends(deps.require_permission("users.manage"))):
    row = db.query_one(
        "SELECT u.*, g.role AS group_role FROM users u JOIN groups g ON g.id=u.group_id WHERE u.id=?",
        (user_id,))
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")
    if row["group_role"] == "admin" and me["role"] != "admin":
        raise HTTPException(status_code=403, detail="只有服务器可以修改服务器账号")
    if body.group_id is not None:
        group = _group(body.group_id)
        if group["role"] == "admin" and row["group_role"] != "admin":
            raise HTTPException(status_code=400, detail="服务器身份只能通过转让产生")
        if row["group_role"] == "admin" and group["role"] != "admin":
            raise HTTPException(status_code=400, detail="请使用服务器转让，不能直接修改服务器分组")
        db.execute("UPDATE users SET group_id=? WHERE id=?", (body.group_id, user_id))
    if body.password:
        db.execute("UPDATE users SET password_hash=?, must_change_password=1 WHERE id=?",
                   (security.hash_password(body.password), user_id))
        db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    return {"ok": True}


@router.delete("/{user_id}")
def delete_user(user_id: int, me=Depends(deps.require_permission("users.manage"))):
    row = db.query_one(
        "SELECT u.id, g.role AS group_role FROM users u JOIN groups g ON g.id=u.group_id WHERE u.id=?",
        (user_id,))
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")
    if row["group_role"] == "admin":
        raise HTTPException(status_code=400, detail="服务器账号不能删除，请先转让服务器身份")
    if user_id == me["id"]:
        raise HTTPException(status_code=400, detail="不能删除自己")
    db.execute("DELETE FROM users WHERE id=?", (user_id,))
    return {"ok": True}


class TransferOwnerBody(BaseModel):
    target_user_id: int
    owner_group_id: int


@router.post("/transfer-owner")
def transfer_owner(body: TransferOwnerBody, me=Depends(deps.owner_required)):
    if body.target_user_id == me["id"]:
        raise HTTPException(status_code=400, detail="请选择其他用户作为新服务器")
    with db.transaction() as connection:
        target = connection.execute("SELECT id FROM users WHERE id=?", (body.target_user_id,)).fetchone()
        owner_group = connection.execute("SELECT id FROM groups WHERE role='admin'").fetchone()
        new_group = connection.execute("SELECT * FROM groups WHERE id=?", (body.owner_group_id,)).fetchone()
        if not target or not new_group or new_group["role"] == "admin":
            raise HTTPException(status_code=400, detail="转让目标或转让后的分组无效")
        connection.execute("UPDATE users SET group_id=? WHERE id=?",
                           (owner_group["id"], body.target_user_id))
        connection.execute("UPDATE users SET group_id=? WHERE id=?",
                           (body.owner_group_id, me["id"]))
    return {"ok": True, "message": "服务器身份已转让"}
