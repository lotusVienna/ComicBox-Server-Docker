"""Safe CBX manifest editing with validated atomic replacement and backups."""
from __future__ import annotations
import datetime as dt
import json
import os
import stat
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Any
from .library import _cbx_info

EDITABLE_FIELDS = {
    "title", "series", "custom_name", "number", "summary", "writer", "source",
    "date", "language_iso", "age_rating", "black_and_white",
    "reading_direction", "characters", "genres", "tags", "web",
}
_LIST_FIELDS = {"characters", "genres", "tags"}
_TEXT_FIELDS = EDITABLE_FIELDS - _LIST_FIELDS - {"black_and_white"}
_locks_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}

def _lock_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())

def sanitize_changes(changes: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(changes, dict) or not changes:
        raise ValueError("至少需要修改一个漫画信息字段")
    unknown = set(changes) - EDITABLE_FIELDS
    if unknown:
        raise ValueError("包含不允许修改的字段：" + ", ".join(sorted(unknown)))
    clean: dict[str, Any] = {}
    for key, value in changes.items():
        if key in _LIST_FIELDS:
            if not isinstance(value, list) or len(value) > 500:
                raise ValueError(f"{key} 必须是最多 500 项的数组")
            values=[]
            for entry in value:
                if not isinstance(entry, str) or len(entry) > 200:
                    raise ValueError(f"{key} 中的每一项必须是 200 字以内的文本")
                entry=entry.strip()
                if entry and entry not in values:
                    values.append(entry)
            clean[key]=values
        elif key == "black_and_white":
            if value is not None and not isinstance(value, bool):
                raise ValueError("black_and_white 只能是 true、false 或 null")
            clean[key]=value
        else:
            if not isinstance(value, str) or len(value) > (20000 if key == "summary" else 2000):
                raise ValueError(f"{key} 必须是有效文本，且不能超过允许长度")
            clean[key]=value.strip()
    if "reading_direction" in clean and clean["reading_direction"] not in {"rtl", "ltr"}:
        raise ValueError("reading_direction 只能是 rtl 或 ltr")
    if "web" in clean and clean["web"] and not clean["web"].startswith(("https://", "http://")):
        raise ValueError("web 必须是 http:// 或 https:// 开头的网址")
    if "date" in clean and clean["date"]:
        try: dt.date.fromisoformat(clean["date"])
        except ValueError as exc: raise ValueError("date 必须使用 YYYY-MM-DD 格式") from exc
    return clean

def update_cbx_manifest(path: Path, changes: dict[str, Any], backup_dir: Path, max_entries: int = 20000) -> tuple[dict, str]:
    """Rebuild archive to a same-directory temp, verify CRC/schema, retain backup, then replace."""
    changes=sanitize_changes(changes)
    if path.suffix.lower() != ".cbx" or not path.is_file():
        raise ValueError("只允许编辑存在的 CBX 文件")
    lock=_lock_for(path)
    if not lock.acquire(blocking=False):
        raise RuntimeError("该漫画正在被另一个编辑任务修改")
    temp_path=None
    original_stat = path.stat()
    try:
        with zipfile.ZipFile(path, "r") as src:
            names=src.namelist()
            if len(names) > max_entries:
                raise ValueError("CBX 条目数量超过服务器限制，拒绝修改")
            if len(names) != len(set(names)):
                raise ValueError("CBX 包含重复文件条目，拒绝修改")
            if src.testzip() is not None:
                raise ValueError("原始 CBX CRC 校验失败，拒绝修改")
            manifest=json.loads(src.read("manifest.json").decode("utf-8"))
            _cbx_info(src, set(names))
            original_id=manifest.get("comic_id")
            original_page_count=manifest.get("page_count")
            manifest.update(changes)
            manifest["display_name"] = " ".join(part for part in (str(manifest.get("custom_name") or "").strip(), str(manifest.get("number") or "").strip()) if part)
            manifest["updated_at"]=dt.datetime.now(dt.timezone.utc).isoformat()
            fd, temp_name=tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
            os.close(fd); temp_path=Path(temp_name)
            with zipfile.ZipFile(temp_path, "w", allowZip64=True) as dst:
                dst.comment=src.comment
                for info in src.infolist():
                    if info.filename == "manifest.json":
                        payload=json.dumps(manifest,ensure_ascii=False,indent=2).encode("utf-8")
                    else:
                        payload=src.read(info.filename)
                    dst.writestr(info,payload)
            os.chmod(temp_path, stat.S_IMODE(original_stat.st_mode))
        # Full archive integrity and schema validation before any original is replaced.
        with zipfile.ZipFile(temp_path,"r") as check:
            if check.testzip() is not None:
                raise ValueError("修改后的 CBX CRC 校验失败")
            checked=json.loads(check.read("manifest.json").decode("utf-8"))
            _cbx_info(check,set(check.namelist()))
        if checked.get("comic_id") != original_id or checked.get("page_count") != original_page_count:
            raise ValueError("保护性检查失败：comic_id 或 page_count 发生变化")
        backup_dir.mkdir(parents=True,exist_ok=True)
        import hashlib
        rel_key=hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:16]
        backup=backup_dir / f"{path.stem}.{rel_key}.{dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.cbx.bak"
        # Backup must be durable before atomic replacement.
        with path.open("rb") as src_file, backup.open("xb") as backup_file:
            while True:
                chunk=src_file.read(1024*1024)
                if not chunk: break
                backup_file.write(chunk)
            backup_file.flush(); os.fsync(backup_file.fileno())
        try:
            os.replace(temp_path,path); temp_path=None
            try:
                dir_fd = os.open(path.parent, os.O_RDONLY)
                try: os.fsync(dir_fd)
                finally: os.close(dir_fd)
            except OSError:
                pass
            with zipfile.ZipFile(path,"r") as final:
                if final.testzip() is not None: raise ValueError("替换后的 CBX CRC 校验失败")
                final_manifest=json.loads(final.read("manifest.json").decode("utf-8"))
                _cbx_info(final,set(final.namelist()))
            if final_manifest.get("comic_id") != original_id:
                raise ValueError("最终验证失败：comic_id 不一致")
        except Exception:
            rollback = path.with_name(f".{path.name}.rollback.tmp")
            with backup.open("rb") as src_file, rollback.open("wb") as dst_file:
                while True:
                    chunk = src_file.read(1024 * 1024)
                    if not chunk: break
                    dst_file.write(chunk)
                dst_file.flush(); os.fsync(dst_file.fileno())
            os.replace(rollback, path)
            raise
        return final_manifest,str(backup)
    finally:
        if temp_path is not None: temp_path.unlink(missing_ok=True)
        lock.release()
