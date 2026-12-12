from __future__ import annotations
import json
import re
import zipfile
import time
import sqlite3
from pathlib import Path, PurePosixPath
from typing import Any
from .identity import resolve_comic_uuid

ARCHIVE_EXTENSIONS = {".cbz", ".cbx"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
IGNORED = {"thumbs.db", "desktop.ini", ".ds_store"}

def natural_key(value: str):
    return [int(part) if part.isdigit() else part.casefold()
            for part in re.split(r"(\d+)", value)]

def _safe_member(name: str) -> bool:
    p = PurePosixPath(name)
    return not p.is_absolute() and ".." not in p.parts and "\\" not in name

def _archives(root: Path):
    if not root.exists():
        return
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in ARCHIVE_EXTENSIONS:
            # Avoid exposing hidden/system files and symlinks outside the library.
            if any(part.startswith(".") for part in path.relative_to(root).parts):
                continue
            try:
                path.resolve().relative_to(root.resolve())
            except ValueError:
                continue
            yield path

def _cbx_info(archive: zipfile.ZipFile, names: set[str]) -> tuple[dict, list[dict]]:
    if "manifest.json" not in names or "index.json" not in names:
        raise ValueError("Invalid CBX: metadata missing")
    manifest = json.loads(archive.read("manifest.json"))
    index = json.loads(archive.read("index.json"))
    if manifest.get("format") != "CBX" or manifest.get("schema_version") != 1:
        raise ValueError("Unsupported CBX schema")
    pages = index.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError("Invalid CBX page index")
    safe_pages = []
    for page in pages:
        member = page.get("path") if isinstance(page, dict) else None
        if not isinstance(member, str) or not member.startswith("pages/") or member not in names or not _safe_member(member):
            raise ValueError("Invalid CBX page path")
        safe_pages.append(page)
    if int(manifest.get("page_count", -1)) != len(safe_pages):
        raise ValueError("CBX page count mismatch")
    return manifest, safe_pages

def inspect_archive(path: Path, max_entries: int = 20000, database_path: Path | None = None) -> dict[str, Any]:
    with zipfile.ZipFile(path, "r") as archive:
        infos = archive.infolist()
        if len(infos) > max_entries:
            raise ValueError("Archive contains too many entries")
        names = {info.filename for info in infos}
        if path.suffix.lower() == ".cbx":
            manifest, pages = _cbx_info(archive, names)
            title = (manifest.get("custom_name") or manifest.get("title")
                     or manifest.get("display_name") or path.stem)
            item = {"id": path.as_posix(), "filename": path.name, "format": "CBX",
                    "title": str(title), "page_count": len(pages),
                    "metadata": manifest}
            if database_path is not None:
                item["comic_id"] = resolve_comic_uuid(
                    path, database_path, manifest.get("comic_id")
                )
            return item
        image_names = [n for n in names if not n.endswith("/")
                       and PurePosixPath(n).suffix.lower() in IMAGE_EXTENSIONS
                       and PurePosixPath(n).name.lower() not in IGNORED
                       and not n.startswith("__MACOSX/") and _safe_member(n)]
        image_names.sort(key=natural_key)
        item = {"id": path.as_posix(), "filename": path.name, "format": "CBZ",
                "title": path.stem, "page_count": len(image_names), "metadata": {}}
        if database_path is not None:
            item["comic_id"] = resolve_comic_uuid(path, database_path)
        return item

def classify_comic(item: dict, relative_path: str) -> dict:
    """Classify metadata first while preserving the PC client's Mode-A folder tree.

    Mode A navigates one directory level at a time: archives in the current
    folder are volumes; child folders are separate series cards and are never
    mixed into the volume sort order.
    """
    parts = PurePosixPath(relative_path).parts
    meta = item.get("metadata") or {}
    metadata_category = str(meta.get("series") or meta.get("title") or "").strip()
    folder_category = parts[0] if len(parts) > 1 else ""
    filename = Path(relative_path).stem
    haystack = f"{metadata_category} {folder_category} {filename}".casefold()
    known = ("fate", "无职转生", "王者荣耀", "ai generated")
    matched = next((name for name in known if name.casefold() in haystack), "")
    category = metadata_category or folder_category or matched or "未分类"
    item["category"] = category
    item["folder"] = "/".join(parts[:-1])
    item["parent_folder"] = "/".join(parts[:-1])
    item["folder_parts"] = list(parts[:-1])
    item["category_source"] = "metadata" if metadata_category else ("folder" if folder_category else ("filename" if matched else "other"))
    try:
        item["modified_at"] = Path(item["_absolute_path"]).stat().st_mtime
    except (KeyError, OSError):
        item["modified_at"] = 0
    return item


def _reading_state(database_path: Path | None, path: Path) -> int:
    if database_path is None:
        return {"page": 0, "updated_at": 0}
    try:
        with sqlite3.connect(str(database_path), timeout=5) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS reading_progress (
                path TEXT PRIMARY KEY, page INTEGER NOT NULL DEFAULT 1,
                updated_at REAL NOT NULL)""")
            row = db.execute("SELECT page,updated_at FROM reading_progress WHERE path=?", (str(path.resolve()),)).fetchone()
            return {"page": int(row[0]), "updated_at": float(row[1])} if row else {"page": 0, "updated_at": 0}
    except sqlite3.Error:
        return {"page": 0, "updated_at": 0}


def list_library(root: Path, max_entries: int = 20000, database_path: Path | None = None) -> list[dict]:
    items = []
    for path in _archives(root):
        try:
            item = inspect_archive(path, max_entries, database_path)
            relative = path.relative_to(root).as_posix()
            item["id"] = relative
            item["_absolute_path"] = str(path)
            classify_comic(item, relative)
            progress = _reading_state(database_path, path)
            item["last_page"] = progress["page"]
            item["progress_updated"] = progress["updated_at"]
            item.pop("_absolute_path", None)
            items.append(item)
        except (OSError, ValueError, zipfile.BadZipFile, KeyError, json.JSONDecodeError):
            # One damaged archive must not prevent the rest of the library loading.
            continue
    return sorted(items, key=lambda x: natural_key(x["title"]))


def find_folder_cover(root: Path, folder: str) -> Path | None:
    """Return the preferred cover image directly inside a library folder."""
    if not folder or "\\" in folder:
        return None
    relative = PurePosixPath(folder)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    directory = (root / Path(*relative.parts)).resolve()
    try:
        directory.relative_to(root.resolve())
    except ValueError:
        return None
    if not directory.is_dir():
        return None
    candidates = {}
    try:
        for entry in directory.iterdir():
            if not entry.is_file() or entry.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            stem = entry.stem.casefold()
            if stem == "cover":
                rank = 0
            elif re.fullmatch(r"cover[1-9][0-9]*", stem):
                rank = int(stem[5:])
            else:
                continue
            candidates.setdefault(rank, []).append(entry)
    except OSError:
        return None
    if not candidates:
        return None
    # Stable extension preference when several formats exist for one cover number.
    ext_order = {".jpg": 0, ".jpeg": 1, ".png": 2, ".webp": 3, ".gif": 4, ".bmp": 5}
    rank = min(candidates)
    return sorted(candidates[rank], key=lambda x: (ext_order.get(x.suffix.lower(), 99), x.name.casefold()))[0]

def get_page(root: Path, comic_id: str, page_number: int, max_entries: int = 20000) -> tuple[bytes, str]:
    if not comic_id or "\\" in comic_id:
        raise FileNotFoundError
    relative = Path(comic_id)
    if relative.is_absolute() or ".." in relative.parts:
        raise FileNotFoundError
    path = (root / relative).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        raise FileNotFoundError
    if not path.is_file() or path.suffix.lower() not in ARCHIVE_EXTENSIONS:
        raise FileNotFoundError
    with zipfile.ZipFile(path, "r") as archive:
        infos = archive.infolist()
        if len(infos) > max_entries:
            raise ValueError("Archive contains too many entries")
        names = {info.filename for info in infos}
        if path.suffix.lower() == ".cbx":
            _, pages = _cbx_info(archive, names)
            page = next((p for p in pages if int(p.get("number", 0)) == page_number), None)
            member = page["path"] if page else None
        else:
            candidates = [n for n in names if not n.endswith("/")
                          and PurePosixPath(n).suffix.lower() in IMAGE_EXTENSIONS
                          and PurePosixPath(n).name.lower() not in IGNORED
                          and not n.startswith("__MACOSX/") and _safe_member(n)]
            candidates.sort(key=natural_key)
            member = candidates[page_number - 1] if 1 <= page_number <= len(candidates) else None
        if not member:
            raise IndexError("Page not found")
        raw = archive.read(member)
        suffix = PurePosixPath(member).suffix.lower()
        mime = {".jpg":"image/jpeg",".jpeg":"image/jpeg",".png":"image/png",
                ".webp":"image/webp",".gif":"image/gif",".bmp":"image/bmp"}.get(suffix,"application/octet-stream")
        return raw, mime
