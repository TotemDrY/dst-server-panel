"""登录、登出、当前用户、改密。"""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import db, deps, security

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


def _user_dict(row):
    return {"id": row["id"], "username": row["username"], "role": row["role"],
            "role_name": row["role_name"], "group_id": row["group_id"], "level": row["level"],
            "permissions": row["permissions"],
            "must_change_password": bool(row["must_change_password"])}


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response):
    key = f"{request.client.host if request.client else '?'}:{body.username}"
    locked = security.login_throttle(key)
    if locked:
        raise HTTPException(status_code=429, detail=f"尝试次数过多，请 {locked} 秒后重试")
    row = db.query_one("SELECT * FROM users WHERE username = ?", (body.username,))
    if not row or not security.verify_password(body.password, row["password_hash"]):
        security.record_login_fail(key)
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    security.clear_login_fails(key)
    token = security.create_session(row["id"])
    response.set_cookie(deps.SESSION_COOKIE, token, max_age=security.SESSION_TTL,
                        httponly=True, samesite="lax", secure=request.url.scheme == "https")
    return {"user": _user_dict(security.get_session_user(token))}


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(deps.SESSION_COOKIE, "")
    if token:
        security.destroy_session(token)
    response.delete_cookie(deps.SESSION_COOKIE, secure=request.url.scheme == "https")
    return {"ok": True}


@router.get("/me")
def me(user=Depends(deps.current_user)):
    return {"user": _user_dict(user)}


class ChangePasswordBody(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/change_password")
def change_password(body: ChangePasswordBody, request: Request,
                    user=Depends(deps.current_user)):
    row = db.query_one("SELECT * FROM users WHERE id = ?", (user["id"],))
    if not security.verify_password(body.old_password, row["password_hash"]):
        raise HTTPException(status_code=400, detail="原密码错误")
    db.execute("UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
               (security.hash_password(body.new_password), user["id"]))
    # 使其他会话失效，仅保留当前会话
    token = request.cookies.get(deps.SESSION_COOKIE, "")
    db.execute("DELETE FROM sessions WHERE user_id = ? AND token != ?",
               (user["id"], token))
    return {"ok": True}
