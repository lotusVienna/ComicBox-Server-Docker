import json
import uuid
import zipfile
from pathlib import Path
from io import BytesIO

from PIL import Image

from app.library import inspect_archive, list_library


def _image():
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "purple").save(buffer, "PNG")
    return buffer.getvalue()


def _cbz(path: Path):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("1.png", _image())


def _cbx(path: Path, comic_uuid: str):
    manifest = {
        "format": "CBX",
        "schema_version": 1,
        "page_count": 1,
        "title": "CBX",
        "comic_id": comic_uuid,
    }
    index = {"index_version": 1, "pages": [{"number": 1, "path": "pages/1.png"}]}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("index.json", json.dumps(index))
        archive.writestr("pages/1.png", _image())


def test_cbz_uuid_is_persistent_and_survives_rename(tmp_path):
    library = tmp_path / "library"
    library.mkdir()
    database = tmp_path / "data" / "comicbox.sqlite3"
    original = library / "sample.cbz"
    _cbz(original)

    first = inspect_archive(original, database_path=database)["comic_id"]
    uuid.UUID(first)

    renamed = library / "renamed.cbz"
    original.rename(renamed)
    second = inspect_archive(renamed, database_path=database)["comic_id"]

    assert second == first


def test_cbx_embedded_uuid_is_preserved(tmp_path):
    comic_uuid = str(uuid.uuid4())
    archive = tmp_path / "native.cbx"
    _cbx(archive, comic_uuid)

    item = inspect_archive(
        archive, database_path=tmp_path / "data" / "comicbox.sqlite3"
    )
    assert item["comic_id"] == comic_uuid


def test_library_keeps_path_id_and_adds_comic_uuid(tmp_path):
    archive = tmp_path / "demo.cbz"
    _cbz(archive)
    items = list_library(
        tmp_path, database_path=tmp_path / "data" / "comicbox.sqlite3"
    )
    assert len(items) == 1
    assert items[0]["id"] == "demo.cbz"
    uuid.UUID(items[0]["comic_id"])
