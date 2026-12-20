"""DST Web Panel 后端入口。"""
import asyncio
import logging
import os
import secrets
import threading
import time

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, db, security
from .dst import credentials, metrics, mods, paths, players, process, saves, transfer
from .routers import auth, cluster, console, library, mods as mods_router
from .routers import players as players_router
from .routers import saves as saves_router
from .routers import server, users, worldsettings

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("dst-panel")

app = FastAPI(title="DST Web Panel", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def cache_static_assets(request, call_next):
    """带内容哈希的 /assets/ 文件长缓存；index.html 不缓存。"""
    resp = await call_next(request)
    if request.url.path.startswith("/assets/"):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.url.path == "/" or request.url.path.endswith(".html"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp

for r in (auth.router, users.router, server.router, console.router,
          players_router.router, worldsettings.router, saves_router.router,
          mods_router.router, cluster.router, library.router):
    app.include_router(r, prefix="/api")


@app.exception_handler(process.ProcessError)
@app.exception_handler(credentials.CredentialError)
@app.exception_handler(transfer.TransferError)
@app.exception_handler(saves.SaveError)
@app.exception_handler(mods.ModError)
@app.exception_handler(players.PlayerError)
async def domain_error_handler(request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=400, content={"detail": str(exc)})


def _init_admin():
    if db.query_one("SELECT id FROM users LIMIT 1"):
        return
    password = secrets.token_urlsafe(12)
    group_id = db.query_one("SELECT id FROM groups WHERE role='admin'")["id"]
    db.execute(
        "INSERT INTO users(username, password_hash, role, group_id, must_change_password, created_at) "
        "VALUES(?,?,?,?,1,?)",
        ("host", security.hash_password(password), "admin", group_id, time.time()))
    notice = os.path.join(config.DATA_DIR, "INITIAL_ADMIN.txt")
    with open(notice, "w") as f:
        f.write(f"初始账号: host\n初始密码: {password}\n"
                f"首次登录后会强制要求修改密码。登录后请删除此文件。\n")
    os.chmod(notice, 0o600)
    log.warning("=" * 60)
    log.warning("初始账号: host  初始密码: %s", password)
    log.warning("（已写入 %s，首次登录后请修改密码并删除该文件）", notice)
    log.warning("=" * 60)


def _auto_start_shards():
    if not config.get("auto_start_shards"):
        return
    if not paths.has_token() or not os.path.exists(config.SERVER_BIN):
        return

    def _start():
        time.sleep(3)
        try:
            offset = process.start("Master")
            if not process.wait_master_ready(timeout=120, since_offset=offset or 0):
                raise process.ProcessError("Master 未在 120 秒内就绪")
            process.start("Caves")
            log.info("已按配置自动启动游戏分片")
        except process.ProcessError as e:
            log.error("自动启动分片失败: %s", e)
    threading.Thread(target=_start, daemon=True).start()


@app.on_event("startup")
async def startup():
    config.ensure_dirs()
    db.conn()
    _init_admin()
    paths.ensure_cluster_skeleton()
    mods.regenerate_setup_file()
    asyncio.create_task(metrics.sampler_loop())
    _auto_start_shards()


# ---- 前端静态文件（SPA） ----
if os.path.isdir(config.FRONTEND_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(config.FRONTEND_DIST, "assets")),
              name="assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str):
        if full_path.startswith("api"):
            raise HTTPException(status_code=404)
        root = os.path.realpath(config.FRONTEND_DIST)
        candidate = os.path.realpath(os.path.join(root, full_path))
        if full_path and os.path.commonpath((root, candidate)) == root and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(root, "index.html"))
else:
    @app.get("/")
    async def no_frontend():
        return {"message": "DST Panel API 运行中（前端尚未构建）", "docs": "/api 前缀"}
