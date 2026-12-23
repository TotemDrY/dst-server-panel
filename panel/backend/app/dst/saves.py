"""存档打包、上传、恢复。"""
import os
import re
import secrets
import shutil
import tempfile
import time
import zipfile

from .. import config
from . import clusterini, paths, process


class SaveError(Exception):
    pass


def _require_stopped(cluster: str = None):
    """只有操作运行中的存档时才要求停服（编辑其他存档的文件不影响运行）。"""
    if paths.resolve_cluster_dir(cluster) != paths.cluster_dir():
        return
    if process.restart_running():
        raise SaveError("分片正在启动或重启，请等待完成")
    running = [s for s in config.SHARDS if process.is_running(s)]
    if running:
        raise SaveError(f"服务器正在运行（{', '.join(running)}），请先停止服务器再操作存档")


def _sanitized_cluster_ini(content: bytes) -> bytes:
    ini = clusterini.loads(content.decode("utf-8", errors="replace"))
    ini.setdefault("NETWORK", {})["cluster_password"] = ""
    ini.setdefault("SHARD", {})["cluster_key"] = secrets.token_hex(8)
    return clusterini.dumps(ini).encode("utf-8")


def _make_zip(dest_path: str, cluster: str = None, include_secrets: bool = True):
    cdir = paths.resolve_cluster_dir(cluster)
    with zipfile.ZipFile(dest_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(cdir):
            dirs[:] = [d for d in dirs if d != "backup"]  # 游戏自带滚动备份不打包
            for fn in files:
                if fn in ("server_log.txt", "panel_console.log"):
                    continue
                if not include_secrets and fn == "cluster_token.txt":
                    continue
                full = os.path.join(root, fn)
                arc = os.path.relpath(full, cdir)
                if not include_secrets and arc.replace("\\", "/").split("/")[-1] == "cluster.ini":
                    info = zipfile.ZipInfo.from_file(full, arc)
                    with open(full, "rb") as f:
                        zf.writestr(info, _sanitized_cluster_ini(f.read()))
                else:
                    zf.write(full, arc)


def create_backup(label: str = "manual", cluster: str = None) -> str:
    label = re.sub(r"\.zip$", "", (label or "manual").strip(), flags=re.IGNORECASE) or "manual"
    if len(label) > 64 or label.startswith(".") or "/" in label or "\\" in label or any(ord(c) < 32 for c in label):
        raise SaveError("备份名称包含非法字符或超过 64 个字符")
    directory = os.path.basename(paths.resolve_cluster_dir(cluster))
    os.makedirs(config.BACKUP_DIR, exist_ok=True)
    base_name = f"{directory}_{time.strftime('%Y%m%d_%H%M%S')}_{label}"
    for index in range(1000):
        name = base_name + (f"_{index}" if index else "") + ".zip"
        if os.path.exists(_archive_path(name)):
            continue
        dest = os.path.join(config.BACKUP_DIR, name)
        try:
            fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            continue
        os.close(fd)
        try:
            _make_zip(dest, cluster)
            # Persist the owner even when names/labels themselves contain timestamps.
            with zipfile.ZipFile(dest, "a") as zf:
                zf.comment = ("dst-panel:" + directory).encode()
        except Exception:
            os.unlink(dest)
            raise
        return name
    raise SaveError("无法生成唯一的备份文件名，请更换备份名称")


def _archive_path(name):
    return os.path.join(config.BACKUP_DIR, "retained", name)


def backup_cluster(name: str) -> str | None:
    # Never infer ownership from a display name or a shared prefix.
    if len(re.findall(r"(?=_[0-9]{8}_[0-9]{6}_)", name)) > 1:
        try:
            with zipfile.ZipFile(backup_path(name)) as zf:
                owner = re.fullmatch(rb"dst-panel:([A-Za-z0-9_-]{2,64})", zf.comment)
                return owner.group(1).decode() if owner else None
        except (OSError, zipfile.BadZipFile):
            return None
    match = re.fullmatch(r"([A-Za-z0-9_-]{2,64}?)_[0-9]{8}_[0-9]{6}_.+[.]zip", name)
    return match.group(1) if match else None


def archive_backups(cluster):
    """Keep retired ZIPs downloadable but outside the next world's restore/delete set."""
    owned = list_backups(cluster)
    for row in owned:
        if row["cluster"] != cluster:
            continue
        name = row["name"]
        dest = _archive_path(name)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(dest):
            raise SaveError("已保留同名备份，请先核对备份列表")
        os.rename(backup_path(name), dest)
    return [row for row in owned if row["cluster"] == cluster]


def backup_display_name(name: str) -> str:
    try:
        with zipfile.ZipFile(backup_path(name)) as zf:
            candidates = [n for n in zf.namelist() if n == "cluster.ini" or n.endswith("/cluster.ini")]
            if not candidates:
                return ""
            ini = clusterini.loads(zf.read(candidates[0]).decode("utf-8", errors="replace"))
    except (OSError, zipfile.BadZipFile, KeyError):
        return ""
    return ini.get("NETWORK", {}).get("cluster_name", "")


def list_backups(cluster: str = None) -> list:
    out = []
    for archived in (False, True):
        if archived and cluster:
            continue
        directory = _archive_path("") if archived else config.BACKUP_DIR
        if not os.path.isdir(directory):
            continue
        for fn in os.listdir(directory):
            if not fn.endswith(".zip"):
                continue
            related = backup_cluster(fn)
            if cluster and related is not None and related != cluster:
                continue
            st = os.stat(os.path.join(directory, fn))
            out.append({"name": fn, "size": st.st_size, "mtime": st.st_mtime,
                        "cluster": related, "archived": archived})
    return sorted(out, key=lambda row: row["mtime"], reverse=True)


def backup_path(name: str) -> str:
    if os.path.basename(name) != name or not name.endswith(".zip"):
        raise SaveError("非法的备份文件名")
    full = os.path.join(config.BACKUP_DIR, name)
    if not os.path.exists(full):
        full = _archive_path(name)
    if not os.path.exists(full):
        raise SaveError("备份不存在")
    return full


def delete_backup(name: str):
    os.remove(backup_path(name))


def delete_cluster(cluster: str, delete_backups: bool = False) -> dict:
    _require_stopped(cluster)
    cdir = paths.resolve_cluster_dir(cluster)
    if not os.path.exists(os.path.join(cdir, "cluster.ini")):
        raise SaveError("该目录不是有效存档（缺少 cluster.ini）")
    active = os.path.abspath(cdir) == os.path.abspath(paths.cluster_dir())
    remaining = [row for row in paths.list_local_clusters() if row["dir"] != cluster]
    if active and not remaining:
        raise SaveError("这是唯一的开服存档，请先新建另一个存档再删除")
    owned_backups = archive_backups(cluster)
    try:
        shutil.rmtree(cdir)
    except OSError as e:
        raise SaveError(f"删除存档目录失败: {e}")

    active_cluster = None
    if active:
        active_cluster = remaining[0]["dir"]
        cfg = config.load_config()
        cfg["cluster_name"] = active_cluster
        config.save_config(cfg)

    failed_backups = []
    if delete_backups:
        for row in owned_backups:
            try:
                delete_backup(row["name"])
            except (OSError, SaveError):
                failed_backups.append(row["name"])
    return {
        "active_cluster": active_cluster,
        "backup_count": len(owned_backups),
        "deleted_backups": len(owned_backups) - len(failed_backups) if delete_backups else 0,
        "failed_backups": failed_backups,
    }


def _find_cluster_root(zip_path: str, extract_to: str) -> str:
    """解压并定位包含 cluster.ini 的目录（兼容套了一层目录的 zip）。"""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = zf.infolist()
            if len(infos) > 20000 or sum(info.file_size for info in infos) > 4 * 1024 ** 3:
                raise SaveError("zip 解压后过大或文件数量过多")
            for info in infos:
                parts = info.filename.replace("\\", "/").split("/")
                if info.filename.startswith(("/", "\\")) or ".." in parts:
                    raise SaveError("zip 包含非法路径")
            zf.extractall(extract_to)
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as e:
        raise SaveError(f"无法读取 zip 存档: {e}")
    if os.path.exists(os.path.join(extract_to, "cluster.ini")):
        return extract_to
    for entry in os.listdir(extract_to):
        sub = os.path.join(extract_to, entry)
        if os.path.isdir(sub) and os.path.exists(os.path.join(sub, "cluster.ini")):
            return sub
    raise SaveError("zip 中未找到 cluster.ini，不是有效的存档")


def _replace_cluster(new_root: str, keep_token: bool, cluster: str = None):
    cdir = paths.resolve_cluster_dir(cluster)
    saved_token = ""
    if keep_token:
        token_file = os.path.join(cdir, "cluster_token.txt")
        if os.path.exists(token_file):
            with open(token_file, encoding="utf-8") as f:
                saved_token = f.read().strip()

    staging = tempfile.mkdtemp(prefix=".dst-panel-new-", dir=config.KLEI_DIR)
    previous = None
    replaced = False
    try:
        shutil.copytree(new_root, staging, dirs_exist_ok=True)
        if saved_token:
            token_file = os.path.join(staging, "cluster_token.txt")
            with open(token_file, "w", encoding="utf-8") as f:
                f.write(saved_token + "\n")
            os.chmod(token_file, 0o600)
        previous = tempfile.mkdtemp(prefix=".dst-panel-old-", dir=config.KLEI_DIR)
        os.rmdir(previous)
        os.rename(cdir, previous)
        try:
            os.rename(staging, cdir)
            replaced = True
        except Exception:
            os.rename(previous, cdir)
            raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        if replaced and previous:
            shutil.rmtree(previous, ignore_errors=True)


def export_current_zip(cluster: str = None, include_secrets: bool = True) -> str:
    """打包指定存档到临时文件，返回路径（调用方负责删除）。"""
    cdir = paths.resolve_cluster_dir(cluster)
    if not os.path.exists(os.path.join(cdir, "cluster.ini")):
        raise SaveError("该存档不存在")
    fd, tmp = tempfile.mkstemp(prefix="export_", suffix=".zip", dir=config.DATA_DIR)
    os.close(fd)
    try:
        _make_zip(tmp, cluster, include_secrets=include_secrets)
    except Exception:
        os.unlink(tmp)
        raise
    return tmp


def export_backup_zip(name: str, include_secrets: bool = True) -> str:
    """打包已有备份供下载；脱敏副本是临时文件，由调用方删除。"""
    source = backup_path(name)
    if include_secrets:
        return source
    fd, tmp = tempfile.mkstemp(prefix="backup_export_", suffix=".zip", dir=config.DATA_DIR)
    os.close(fd)
    try:
        with zipfile.ZipFile(source) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dest:
            for info in src.infolist():
                normalized = info.filename.replace("\\", "/")
                if normalized.split("/")[-1] == "cluster_token.txt":
                    continue
                if normalized.split("/")[-1] == "cluster.ini":
                    dest.writestr(info, _sanitized_cluster_ini(src.read(info)))
                elif info.is_dir():
                    dest.writestr(info, b"")
                else:
                    with src.open(info) as source_file, dest.open(info, "w") as dest_file:
                        shutil.copyfileobj(source_file, dest_file, length=1024 * 1024)
    except Exception:
        os.unlink(tmp)
        raise
    return tmp


def import_zip(zip_path: str, keep_token: bool = True, cluster: str = None):
    _require_stopped(cluster)
    cdir = paths.resolve_cluster_dir(cluster)
    with tempfile.TemporaryDirectory(prefix="import_", dir=config.DATA_DIR) as tmp_extract:
        root = _find_cluster_root(zip_path, tmp_extract)
        if os.path.exists(os.path.join(cdir, "cluster.ini")):
            create_backup("pre-import", cluster)
        _replace_cluster(root, keep_token, cluster)


def create_from_backup(name: str, cluster: str, display_name: str):
    paths.validate_cluster_name(cluster)
    target = os.path.join(config.KLEI_DIR, cluster)
    if os.path.exists(target):
        raise SaveError("该存档目录已存在")
    source = backup_path(name)
    staging = None
    try:
        with tempfile.TemporaryDirectory(prefix="create_", dir=config.DATA_DIR) as tmp_extract:
            root = _find_cluster_root(source, tmp_extract)
            staging = tempfile.mkdtemp(prefix=".dst-panel-create-", dir=config.KLEI_DIR)
            shutil.copytree(root, staging, dirs_exist_ok=True)
            ini_path = os.path.join(staging, "cluster.ini")
            ini = clusterini.read_ini(ini_path)
            ini.setdefault("NETWORK", {})["cluster_name"] = display_name
            clusterini.write_ini(ini_path, ini)
            os.rename(staging, target)
            staging = None
    except SaveError:
        raise
    except OSError as e:
        raise SaveError(f"从备份创建存档失败: {e}")
    finally:
        if staging:
            shutil.rmtree(staging, ignore_errors=True)


def restore_backup(name: str, cluster: str = None):
    related = backup_cluster(name)
    target = cluster or config.get("cluster_name")
    if not related or os.path.exists(_archive_path(os.path.basename(name))):
        raise SaveError("该备份不能直接覆盖现有存档，请通过“从备份新建”创建独立存档")
    if related != target:
        raise SaveError(f"该备份属于 {related}，不能恢复到 {target}")
    _require_stopped(cluster)
    path = backup_path(name)
    with tempfile.TemporaryDirectory(prefix="restore_", dir=config.DATA_DIR) as tmp_extract:
        root = _find_cluster_root(path, tmp_extract)
        create_backup("pre-restore", cluster)
        _replace_cluster(root, keep_token=True, cluster=cluster)
