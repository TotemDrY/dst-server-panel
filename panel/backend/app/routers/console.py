"""控制台：自由指令 + 常用指令按钮。"""
import json
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import edits
from .. import config, db, deps
from ..dst import process

router = APIRouter(prefix="/console", tags=["console"])

# 常用指令预设。template 中 {param} 会被替换，字符串参数自动 JSON 转义。
PRESETS = [
    {"id": "save", "name": "保存世界", "command": "c_save()"},
    {"id": "announce", "name": "发送公告",
     "template": "c_announce({text})",
     "params": [{"key": "text", "label": "公告内容", "type": "string"}]},
    {"id": "players", "name": "查看在线玩家",
     "command": 'for _,v in ipairs(TheNet:GetClientTable()) do if v.name ~= "[Host]" then '
                'print(v.name, v.userid, "ping:"..tostring(v.ping)) end end'},
    {"id": "mem", "name": "查看 Lua 内存占用",
     "command": 'print("Memory: "..tostring(collectgarbage("count")/1024).." MB")'},
    {"id": "spawn", "name": "发放物品",
     "template": 'local p=UserToPlayer({player}); if p and p.components.inventory then '
                 'local name=string.lower({prefab}); local given=0; for i=1,{count} do '
                 'local ok,item=pcall(SpawnPrefab,name); if ok and item then '
                 'p.components.inventory:GiveItem(item); given=given+1 else '
                 'print("无效或不可生成的物品代码: "..name); break end end; '
                 'print("已发放 "..given.." 个 "..name) else print("玩家不在当前分片") end',
     "params": [{"key": "player", "label": "在线玩家", "type": "player"},
                {"key": "prefab", "label": "物品代码（如 log、flint）", "type": "string", "strip": True},
                {"key": "count", "label": "数量", "type": "number", "default": 1, "min": 1, "max": 99}]},
    {"id": "revive", "name": "复活玩家",
     "template": 'local p=UserToPlayer({player}); if p then if p:HasTag("playerghost") then '
                 'p:PushEvent("respawnfromghost"); print("已发送复活请求") '
                 'else print("玩家当前不是鬼魂状态") end else print("玩家不在当前分片") end',
     "params": [{"key": "player", "label": "在线玩家", "type": "player"}]},
    {"id": "restore", "name": "恢复玩家状态",
     "template": 'local p=UserToPlayer({player}); if p then '
                 'if p.components.health then p.components.health:SetPercent(1) end; '
                 'if p.components.hunger then p.components.hunger:SetPercent(1) end; '
                 'if p.components.sanity then p.components.sanity:SetPercent(1) end; '
                 'print("玩家状态已恢复") else print("玩家不在当前分片") end',
     "params": [{"key": "player", "label": "在线玩家", "type": "player"}]},
    {"id": "respawn", "name": "返回出生点",
     "template": 'local p=UserToPlayer({player}); if p then '
                 'local x,y,z=TheWorld.components.playerspawner:GetAnySpawnPoint(); '
                 'p.Transform:SetPosition(x,y,z); print("玩家已传送到出生点") '
                 'else print("玩家不在当前分片") end',
     "params": [{"key": "player", "label": "在线玩家", "type": "player"}]},
    {"id": "teleport", "name": "传送至玩家",
     "template": 'local p=UserToPlayer({player}); local target=UserToPlayer({target}); '
                 'if p and target then if p==target then print("不能传送到玩家自己") else '
                 'p.Transform:SetPosition(target.Transform:GetWorldPosition()); '
                 'print("玩家已传送") end else print("玩家或目标不在当前分片") end',
     "params": [{"key": "player", "label": "要传送的玩家", "type": "player"},
                {"key": "target", "label": "目标玩家（同一分片）", "type": "player"}]},
    {"id": "shutdown_save", "name": "保存并关闭服务器", "danger": True,
     "command": "c_shutdown(true)", "all_shards": True},
    {"id": "rollback", "name": "回档存档（0–5 天）", "danger": True,
     "template": "c_rollback({days})", "all_shards": True, "require_all_shards": True,
     "params": [{"key": "days", "label": "回档天数（自动存档通常每天生成一个）",
                 "type": "select", "value_type": "number", "default": 1, "min": 0, "max": 5,
                 "options": [
                     {"value": 0, "label": "0 天（仅重载最近存档）"},
                     {"value": 1, "label": "1 天（回退 1 个快照）"},
                     {"value": 2, "label": "2 天（回退 2 个快照）"},
                     {"value": 3, "label": "3 天（回退 3 个快照）"},
                     {"value": 4, "label": "4 天（回退 4 个快照）"},
                     {"value": 5, "label": "5 天（回退 5 个快照）"},
                 ]}]},
]


@router.get("/status")
def console_status(user=Depends(deps.require_permission("console.execute"))):
    return {"cluster": config.get("cluster_name"),
            "running": {s: process.is_running(s) for s in config.SHARDS}}


@router.get("/presets")
def presets(user=Depends(deps.require_permission("console.execute"))):
    return {"presets": PRESETS}


class ShortcutBody(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    command: str = Field(min_length=1, max_length=2000)


def _shortcut_dict(row):
    return {"id": row["id"], "name": row["name"], "command": row["command"],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def _owned_shortcut(shortcut_id: int, user):
    row = db.query_one("SELECT * FROM console_shortcuts WHERE id=? AND user_id=?",
                       (shortcut_id, user["id"]))
    if not row:
        raise HTTPException(status_code=404, detail="快捷按钮不存在")
    return row


def _validate_shortcut(body: ShortcutBody, user, exclude_id: int = None):
    name = body.name.strip()
    command = body.command.strip()
    if not name or not command:
        raise HTTPException(status_code=400, detail="按钮名称和指令不能为空")
    duplicate = db.query_one(
        "SELECT id FROM console_shortcuts WHERE user_id=? AND name=? COLLATE NOCASE",
        (user["id"], name))
    if duplicate and duplicate["id"] != exclude_id:
        raise HTTPException(status_code=400, detail="已存在同名快捷按钮")
    return name, command


@router.get("/shortcuts")
def list_shortcuts(user=Depends(deps.require_permission("console.execute"))):
    rows = db.query("SELECT * FROM console_shortcuts WHERE user_id=? ORDER BY created_at, id",
                    (user["id"],))
    return {"shortcuts": [_shortcut_dict(row) for row in rows]}


@router.post("/shortcuts")
def create_shortcut(body: ShortcutBody, user=Depends(deps.require_permission("console.execute"))):
    count = db.query_one("SELECT COUNT(*) AS count FROM console_shortcuts WHERE user_id=?",
                         (user["id"],))["count"]
    if count >= 30:
        raise HTTPException(status_code=400, detail="最多保存 30 个自定义快捷按钮")
    name, command = _validate_shortcut(body, user)
    now = time.time()
    shortcut_id = db.execute(
        "INSERT INTO console_shortcuts(user_id, name, command, created_at, updated_at) VALUES(?,?,?,?,?)",
        (user["id"], name, command, now, now))
    return {"shortcut": _shortcut_dict(_owned_shortcut(shortcut_id, user))}


@router.put("/shortcuts/{shortcut_id}")
def update_shortcut(shortcut_id: int, body: ShortcutBody, user=Depends(deps.require_permission("console.execute"))):
    _owned_shortcut(shortcut_id, user)
    name, command = _validate_shortcut(body, user, shortcut_id)
    db.execute("UPDATE console_shortcuts SET name=?, command=?, updated_at=? WHERE id=? AND user_id=?",
               (name, command, time.time(), shortcut_id, user["id"]))
    return {"shortcut": _shortcut_dict(_owned_shortcut(shortcut_id, user))}


@router.delete("/shortcuts/{shortcut_id}")
def delete_shortcut(shortcut_id: int, user=Depends(deps.require_permission("console.execute"))):
    _owned_shortcut(shortcut_id, user)
    db.execute("DELETE FROM console_shortcuts WHERE id=? AND user_id=?", (shortcut_id, user["id"]))
    return {"ok": True}


class ExecBody(BaseModel):
    shard: str
    cluster: str
    command: str = Field(min_length=1, max_length=2000)


@router.post("/exec")
@edits.serialized
def exec_command(body: ExecBody, user=Depends(deps.require_permission("console.execute"))):
    edits.require_active(body.cluster)
    if body.shard not in config.SHARDS:
        raise HTTPException(status_code=400, detail="未知分片")
    if not process.is_running(body.shard):
        raise HTTPException(status_code=400, detail=f"{body.shard} 未在运行")
    try:
        output = process.exec_console(body.shard, body.command)
    except process.ProcessError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"output": output}


class PresetRunBody(BaseModel):
    shard: str
    cluster: str
    preset_id: str
    params: dict = Field(default_factory=dict)


def _render_command(preset: dict, params: dict) -> str:
    if "command" in preset:
        return preset["command"]
    command = preset["template"]
    for p in preset.get("params", []):
        raw = params.get(p["key"], p.get("default", ""))
        if p.get("value_type", p["type"]) == "number":
            if isinstance(raw, bool):
                raise HTTPException(status_code=400, detail=f"参数 {p['label']} 必须是整数")
            try:
                number = int(raw)
            except (TypeError, ValueError, OverflowError):
                raise HTTPException(status_code=400, detail=f"参数 {p['label']} 必须是整数")
            if isinstance(raw, float) and not raw.is_integer():
                raise HTTPException(status_code=400, detail=f"参数 {p['label']} 必须是整数")
            minimum, maximum = p.get("min", 1), p.get("max", 999)
            if not minimum <= number <= maximum:
                raise HTTPException(status_code=400,
                                    detail=f"参数 {p['label']} 必须在 {minimum}–{maximum} 之间")
            if p["type"] == "select":
                allowed = [o.get("value") if isinstance(o, dict) else o for o in p.get("options", [])]
                if number not in allowed:
                    raise HTTPException(status_code=400, detail=f"参数 {p['label']} 不是有效选项")
            value = str(number)
        else:
            text = str(raw).strip() if p.get("strip") else str(raw)
            if not text:
                raise HTTPException(status_code=400, detail=f"参数 {p['label']} 不能为空")
            if p["type"] == "select":
                allowed = [str(o.get("value") if isinstance(o, dict) else o) for o in p.get("options", [])]
                if text not in allowed:
                    raise HTTPException(status_code=400, detail=f"参数 {p['label']} 不是有效选项")
            value = json.dumps(text, ensure_ascii=False)
        command = command.replace("{" + p["key"] + "}", value)
    return command


@router.post("/preset")
@edits.serialized
def run_preset(body: PresetRunBody, user=Depends(deps.require_permission("console.execute"))):
    preset = next((p for p in PRESETS if p["id"] == body.preset_id), None)
    if not preset:
        raise HTTPException(status_code=404, detail="预设不存在")
    edits.require_active(body.cluster)
    if body.shard not in config.SHARDS:
        raise HTTPException(status_code=400, detail="未知分片")
    command = _render_command(preset, body.params)
    targets = list(reversed(config.SHARDS)) if preset.get("all_shards") else [body.shard]
    if preset.get("require_all_shards"):
        stopped = [shard for shard in targets if not process.is_running(shard)]
        if stopped:
            raise HTTPException(status_code=400,
                                detail=f"回档需要森林和洞穴同时在线，请先启动：{', '.join(stopped)}")
    else:
        targets = [shard for shard in targets if process.is_running(shard)]
        if not targets:
            detail = "服务器未在运行" if preset.get("all_shards") else f"{body.shard} 未在运行"
            raise HTTPException(status_code=400, detail=detail)

    outputs = []
    for shard in targets:
        try:
            output = process.exec_console(shard, command)
        except process.ProcessError as e:
            completed = ", ".join(row[0] for row in outputs)
            prefix = f"{completed} 已执行；" if completed else ""
            raise HTTPException(status_code=500,
                                detail=f"{prefix}{shard} 执行失败：{e}。请检查分片状态，避免重复执行")
        outputs.append((shard, output))
    output = "\n".join(f"[{shard}]\n{text}" for shard, text in outputs)
    return {"output": output, "command": command}
