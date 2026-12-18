"""Steam 创意工坊公开详情查询与缓存。"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import config

API_URL = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"
CACHE_TTL = 6 * 3600
MAX_IDS = 50
_lock = threading.RLock()
_cache = None


class WorkshopError(Exception):
    pass


def _cache_path() -> str:
    return os.path.join(config.DATA_DIR, "workshop_details.json")


def _load_cache() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    try:
        with open(_cache_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        _cache = {key: value for key, value in data.items()
                  if isinstance(value, dict) and isinstance(value.get("detail"), dict)} if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        _cache = {}
    return _cache


def _save_cache():
    global _cache
    os.makedirs(config.DATA_DIR, exist_ok=True)
    entries = sorted(_cache.items(), key=lambda row: row[1].get("fetched_at", 0), reverse=True)[:500]
    _cache = dict(entries)
    path = _cache_path()
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_cache, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _plain_text(value: str) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\[(?:h\d|list|table|tr|/list|/table|/tr|/h\d)\]", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"\[\*\]", "\n• ", text)
    text = re.sub(r"\[/?[A-Za-z0-9]+(?:=[^\]]*)?\]", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:6000]


def _integer(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _normalize(item: dict) -> dict:
    workshop_id = str(item.get("publishedfileid", ""))
    tags = [str(tag.get("tag", "")) for tag in item.get("tags", [])
            if isinstance(tag, dict) and tag.get("tag")]
    version = next((tag.split(":", 1)[1] for tag in tags
                    if tag.startswith("version:") and ":" in tag), "")
    preview_url = str(item.get("preview_url", ""))
    if not preview_url.startswith("https://"):
        preview_url = ""
    result = _integer(item.get("result"))
    consumer_app_id = _integer(item.get("consumer_app_id"))
    return {
        "workshop_id": workshop_id,
        "available": result == 1,
        "compatible": result == 1 and consumer_app_id == 322330,
        "title": str(item.get("title", ""))[:500],
        "description": _plain_text(item.get("description", "")),
        "preview_url": preview_url,
        "file_size": _integer(item.get("file_size")),
        "time_created": _integer(item.get("time_created")),
        "time_updated": _integer(item.get("time_updated")),
        "subscriptions": _integer(item.get("subscriptions")),
        "favorited": _integer(item.get("favorited")),
        "tags": tags[:20],
        "version": version,
        "banned": bool(_integer(item.get("banned"))),
        "workshop_url": f"https://steamcommunity.com/sharedfiles/filedetails/?id={workshop_id}",
    }


def _request(workshop_ids: list[str]) -> list[dict]:
    form = [("itemcount", str(len(workshop_ids)))]
    form += [(f"publishedfileids[{index}]", wid) for index, wid in enumerate(workshop_ids)]
    request = urllib.request.Request(
        API_URL, data=urllib.parse.urlencode(form).encode("ascii"),
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "User-Agent": "DST-Web-Panel/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = response.read(10 * 1024 * 1024 + 1)
        if len(payload) > 10 * 1024 * 1024:
            raise WorkshopError("Steam 返回的创意工坊数据过大")
        data = json.loads(payload.decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise WorkshopError(f"Steam 创意工坊暂时不可用（HTTP {e.code}）")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise WorkshopError(f"无法连接 Steam 创意工坊：{e.reason if hasattr(e, 'reason') else e}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise WorkshopError("Steam 返回了无法解析的创意工坊数据")
    details = data.get("response", {}).get("publishedfiledetails") if isinstance(data, dict) else None
    if not isinstance(details, list):
        raise WorkshopError("Steam 未返回创意工坊详情")
    return details


def get_details(workshop_ids: list[str], refresh: bool = False) -> dict:
    ids = list(dict.fromkeys(workshop_ids))
    if not ids or len(ids) > MAX_IDS:
        raise WorkshopError(f"每次请查询 1～{MAX_IDS} 个 Mod")
    now = time.time()
    with _lock:
        cache = _load_cache()
        details = {}
        errors = {}
        missing = []
        for wid in ids:
            cached = cache.get(wid)
            if not refresh and cached and now - cached.get("fetched_at", 0) < CACHE_TTL:
                details[wid] = {**cached["detail"], "stale": False}
            else:
                missing.append(wid)
        if missing:
            try:
                fetched = {str(item.get("publishedfileid", "")): item for item in _request(missing)}
                for wid in missing:
                    item = fetched.get(wid, {"publishedfileid": wid, "result": 0})
                    detail = _normalize(item)
                    details[wid] = {**detail, "stale": False}
                    cache[wid] = {"fetched_at": now, "detail": detail}
                _save_cache()
            except WorkshopError as e:
                for wid in missing:
                    cached = cache.get(wid)
                    if cached:
                        details[wid] = {**cached["detail"], "stale": True}
                    else:
                        errors[wid] = str(e)
        return {"details": list(details.values()), "errors": errors, "fetched_at": now}
