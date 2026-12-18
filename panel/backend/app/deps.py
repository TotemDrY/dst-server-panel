"""FastAPI 依赖：认证与分组权限。"""
from fastapi import Depends, HTTPException, Request

from . import security

SESSION_COOKIE = "dst_session"


def current_user(request: Request):
    token = request.cookies.get(SESSION_COOKIE, "")
    user = security.get_session_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="未登录或会话已过期")
    return user


def has_permission(user, permission: str) -> bool:
    return permission in user.get("permissions", [])


def require_permission(permission: str):
    def checker(user=Depends(current_user)):
        if user["must_change_password"]:
            raise HTTPException(status_code=403, detail="请先修改初始密码")
        if not has_permission(user, permission):
            raise HTTPException(status_code=403, detail="当前分组没有此操作权限")
        return user
    return checker


def owner_required(user=Depends(current_user)):
    if user["must_change_password"]:
        raise HTTPException(status_code=403, detail="请先修改初始密码")
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="只有服务器可以转让服务器身份")
    return user
