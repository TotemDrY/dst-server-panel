#!/usr/bin/env python3
"""从 DST 游戏脚本提取世界设置目录（settings，不含 worldgen）。

数据源：
- data/databundles/scripts.zip 内 scripts/map/customize.lua 的 WORLDSETTINGS_GROUP
- scripts/languages/chinese_s.po 的官方中文翻译

输出：panel/data/settings_catalog.json（原子替换）
  {"Master": {"groups": [{key,name,order,settings:[{key,name,default,options:[{value,name}]}]}]},
   "Caves": {...}, "_meta": {schema_version,build_id,generated_at,warnings}}

用法: .venv/bin/python tools/extract_settings_catalog.py
"""
import json
import os
import re
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config  # noqa: E402

SHARD_WORLDS = {"Master": "forest", "Caves": "cave"}


def read_zip_text(zf: zipfile.ZipFile, name: str) -> str:
    with zf.open(name) as f:
        return f.read().decode("utf-8", errors="replace")


def parse_po(text: str) -> dict:
    """解析 .po 文件 -> {msgctxt: msgstr}（Klei 的 key 在 msgctxt 中）。"""
    entries = {}
    ctx = msgstr = None
    state = None

    def flush():
        nonlocal ctx, msgstr
        if ctx is not None and msgstr is not None:
            entries[ctx] = msgstr
        ctx = msgstr = None

    for line in text.splitlines():
        line = line.strip()
        if line.startswith("msgctxt "):
            flush()
            ctx = eval(line[8:], {}, {})
            state = "ctx"
        elif line.startswith("msgid "):
            state = "id"  # msgid 是英文原文，忽略
        elif line.startswith("msgstr "):
            msgstr = eval(line[7:], {}, {})
            state = "str"
        elif line.startswith('"') and state:
            part = eval(line, {}, {})
            if state == "ctx":
                ctx += part
            elif state == "str":
                msgstr += part
        elif not line:
            flush()
            state = None
    flush()
    return entries


def tr(po: dict, strings_ref: str) -> str:
    """STRINGS.UI.SANDBOXMENU.XXX -> 中文"""
    key = strings_ref.strip()
    if key in po:
        return po[key]
    return key.split(".")[-1]


def extract_string_refs(expr: str) -> list:
    """从 `STRINGS.UI.SANDBOXMENU.A.." "..STRINGS.UI.SANDBOXMENU.B` 提取所有引用。

    注意不能把 `..` 连接符吃进 key 里（段内只允许单点分隔）。
    """
    return re.findall(r"STRINGS(?:\.[A-Z0-9_]+)+", expr)


def tr_refs(po: dict, refs: list) -> str:
    """拼接多个 STRINGS 引用的译文（对应 Lua 的 .. 拼接）。"""
    return " ".join(t for t in (tr(po, r) for r in refs) if t)


def balanced_block(text: str, start: int) -> str:
    """从 start 处的 '{' 开始返回配平的块（含花括号）。"""
    depth, i, in_str = 0, start, None
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
        elif c in ("\"", "'"):
            in_str = c
        elif c == "-" and text[i:i + 2] == "--":
            nl = text.find("\n", i)
            if nl == -1:
                break
            i = nl
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    raise ValueError("块未闭合")


def parse_option_lists(lua: str) -> dict:
    """解析 xxx_descriptions = { {text=..., data=...}, ... } 选项列表。

    列表可能在 if IsPS4() 分支中被多次赋值（PS4 在前，常规在后），后者覆盖前者。
    """
    lists = {}
    for m in re.finditer(r"(?:local\s+)?(\w+)\s*=\s*\{", lua):
        name = m.group(1)
        if not (name.endswith("_descriptions") or name == "autodetect"):
            continue
        try:
            block = balanced_block(lua, m.end() - 1)
        except ValueError:
            continue
        options = []
        for em in re.finditer(
                r"\{\s*text\s*=\s*(.+?),\s*data\s*=\s*(\"(?:[^\"\\]|\\.)*\")\s*\}", block):
            text_expr, data = em.group(1), eval(em.group(2), {}, {})
            options.append({"_refs": extract_string_refs(text_expr), "value": data})
        if options:
            lists[name] = options
    return lists


def parse_settings_group(lua: str) -> list:
    """解析 WORLDSETTINGS_GROUP -> [{key, ref, desc_list, order, items:[...]}]"""
    m = re.search(r"local\s+WORLDSETTINGS_GROUP\s*=\s*\{", lua)
    if not m:
        raise ValueError("未找到 WORLDSETTINGS_GROUP")
    block = balanced_block(lua, m.end() - 1)

    groups = []
    # 组: ["key"] = { ... }  —— 逐个找顶层组块
    for gm in re.finditer(r'\["([a-z0-9_]+)"\]\s*=\s*\{', block):
        gkey = gm.group(1)
        try:
            gblock = balanced_block(block, gm.end() - 1)
        except ValueError:
            continue
        header = gblock[:gblock.find("items") if "items" in gblock else 400]
        text_m = re.search(r"text\s*=\s*(STRINGS\.[A-Z0-9_.]+)", header)
        desc_m = re.search(r"desc\s*=\s*(\w+)", header)
        order_m = re.search(r"order\s*=\s*(\d+)", header)
        items_m = re.search(r"items\s*=\s*\{", gblock)
        if not items_m:
            continue
        iblock = balanced_block(gblock, items_m.end() - 1)
        items = []
        for im in re.finditer(r'\["([a-z0-9_]+)"\]\s*=\s*\{', iblock):
            ikey = im.group(1)
            try:
                body = balanced_block(iblock, im.end() - 1)
            except ValueError:
                continue
            val_m = re.search(r'value\s*=\s*("(?:[^"\\]|\\.)*"|\d+|true|false)', body)
            desc_m2 = re.search(r"desc\s*=\s*(\w+)", body)
            world_m = re.search(r"world\s*=\s*\{([^}]*)\}", body)
            worlds = re.findall(r'"(\w+)"', world_m.group(1)) if world_m else ["forest", "cave"]
            value = eval(val_m.group(1), {}, {}) if val_m else "default"
            items.append({"key": ikey, "default": value,
                          "desc_list": desc_m2.group(1) if desc_m2 else None,
                          "worlds": worlds})
        groups.append({"key": gkey,
                       "ref": text_m.group(1) if text_m else "",
                       "desc_list": desc_m.group(1) if desc_m else None,
                       "order": int(order_m.group(1)) if order_m else 99,
                       "items": items})
    return groups


def installed_build_id() -> str:
    path = os.path.join(config.DST_INSTALL_DIR, "steamapps", "appmanifest_343050.acf")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            content = f.read()
    except OSError:
        return ""
    match = re.search(r'"buildid"\s+"(\d+)"', content)
    return match.group(1) if match else ""


def main():
    scripts_zip = os.path.join(config.DST_INSTALL_DIR, "data", "databundles", "scripts.zip")
    if not os.path.exists(scripts_zip):
        print(f"错误: 未找到 {scripts_zip}（请先安装游戏服务端）")
        sys.exit(1)

    with zipfile.ZipFile(scripts_zip) as zf:
        lua = read_zip_text(zf, "scripts/map/customize.lua")
        po_text = read_zip_text(zf, "scripts/languages/chinese_s.po")

    po = parse_po(po_text)
    option_lists = parse_option_lists(lua)
    raw_groups = parse_settings_group(lua)

    def resolve_options(desc_list):
        out = []
        for o in option_lists.get(desc_list, []):
            name = tr_refs(po, o["_refs"]) if o["_refs"] else o["value"]
            out.append({"value": o["value"], "name": name})
        return out

    catalog = {}
    unresolved = set()
    for shard, world in SHARD_WORLDS.items():
        groups_out = []
        for g in raw_groups:
            settings = []
            for item in g["items"]:
                if world not in item["worlds"]:
                    continue
                desc_list = item["desc_list"] or g["desc_list"]
                options = resolve_options(desc_list)
                if not options:
                    unresolved.add(f"{g['key']}.{item['key']}({desc_list})")
                    continue
                settings.append({
                    "key": item["key"],
                    "name": tr(po, f"STRINGS.UI.CUSTOMIZATIONSCREEN.{item['key'].upper()}"),
                    "default": item["default"],
                    "options": options,
                })
            if settings:
                groups_out.append({
                    "key": g["key"],
                    "name": tr(po, g["ref"]) if g["ref"] else g["key"],
                    "order": g["order"],
                    "settings": settings,
                })
        groups_out.sort(key=lambda x: x["order"])
        catalog[shard] = {"groups": groups_out}

    catalog["_meta"] = {
        "schema_version": 1,
        "build_id": installed_build_id(),
        "generated_at": time.time(),
        "warnings": sorted(unresolved),
    }
    os.makedirs(os.path.dirname(config.CATALOG_PATH), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix="settings_catalog_", suffix=".tmp",
                                    dir=os.path.dirname(config.CATALOG_PATH))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(catalog, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, config.CATALOG_PATH)
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass

    for shard in SHARD_WORLDS:
        n_settings = sum(len(g["settings"]) for g in catalog[shard]["groups"])
        print(f"{shard}: {len(catalog[shard]['groups'])} 组, {n_settings} 个设置项")
    if unresolved:
        print("警告: 以下设置项未找到选项列表，已跳过:", ", ".join(sorted(unresolved)))
    print(f"已写入 {config.CATALOG_PATH}")


if __name__ == "__main__":
    main()
