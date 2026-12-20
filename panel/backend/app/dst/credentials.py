"""跨存档共用的 Klei Token 凭证库。"""
import json
import os
import secrets
import threading
import time

from .. import config
from . import paths


class CredentialError(Exception):
    pass


_lock = threading.RLock()


def _load() -> list:
    try:
        with open(config.CREDENTIALS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("credentials", []) if isinstance(data, dict) else []
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError) as e:
        raise CredentialError(f"无法读取凭证库: {e}")


def _save(items: list):
    tmp = config.CREDENTIALS_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"credentials": items}, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, config.CREDENTIALS_PATH)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _public(item: dict) -> dict:
    token = item["token"]
    return {
        "id": item["id"],
        "name": item["name"],
        "note": item.get("note", ""),
        "preview": f"{token[:8]}…{token[-4:]}",
        "created_at": item["created_at"],
        "updated_at": item["updated_at"],
        "last_used_at": item.get("last_used_at"),
    }


def list_credentials() -> list:
    with _lock:
        return [_public(item) for item in _load()]


def _find(items: list, credential_id: str) -> dict:
    for item in items:
        if item.get("id") == credential_id:
            return item
    raise CredentialError("凭证不存在或已删除")


def _validate_name(name: str) -> str:
    name = name.strip()
    if not 1 <= len(name) <= 64:
        raise CredentialError("凭证名称须为 1~64 个字符")
    return name


def create_credential(name: str, token: str, note: str = "") -> dict:
    name = _validate_name(name)
    token = token.strip()
    note = note.strip()
    if not 10 <= len(token) <= 500 or not token.startswith("pds-g^"):
        raise CredentialError("Token 格式不正确，应以 pds-g^ 开头")
    if len(note) > 200:
        raise CredentialError("备注不能超过 200 个字符")
    now = time.time()
    with _lock:
        items = _load()
        if any(item["name"].casefold() == name.casefold() for item in items):
            raise CredentialError("已存在同名凭证")
        if any(item["token"] == token for item in items):
            raise CredentialError("该 Token 已保存在凭证库中")
        item = {
            "id": secrets.token_hex(8), "name": name, "token": token,
            "note": note, "created_at": now, "updated_at": now,
            "last_used_at": None,
        }
        items.append(item)
        _save(items)
        return _public(item)


def update_credential(credential_id: str, name: str, note: str = "") -> dict:
    name = _validate_name(name)
    note = note.strip()
    if len(note) > 200:
        raise CredentialError("备注不能超过 200 个字符")
    with _lock:
        items = _load()
        item = _find(items, credential_id)
        if any(other["id"] != credential_id and other["name"].casefold() == name.casefold()
               for other in items):
            raise CredentialError("已存在同名凭证")
        item.update(name=name, note=note, updated_at=time.time())
        _save(items)
        return _public(item)


def delete_credential(credential_id: str):
    with _lock:
        items = _load()
        item = _find(items, credential_id)
        items.remove(item)
        _save(items)


def apply_credential(credential_id: str, cluster: str) -> dict:
    cdir = paths.resolve_cluster_dir(cluster)
    with _lock:
        items = _load()
        item = _find(items, credential_id)
        path = os.path.join(cdir, "cluster_token.txt")
        paths.backup_config_file(path)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(item["token"] + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        item["last_used_at"] = time.time()
        _save(items)
        return {"credential": _public(item), "cluster": os.path.basename(cdir)}
