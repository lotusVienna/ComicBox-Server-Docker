import json
import zipfile
from pathlib import Path
from PIL import Image
from io import BytesIO

from app.library import inspect_archive, list_library, get_page

def image_bytes(color="red"):
    buf = BytesIO()
    Image.new("RGB", (20, 30), color).save(buf, "PNG")
    return buf.getvalue()

def make_cbz(path: Path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("10.png", image_bytes("red"))
        z.writestr("2.png", image_bytes("blue"))
        z.writestr("1.png", image_bytes("green"))

def make_cbx(path: Path):
    page = image_bytes()
    manifest = {"format":"CBX", "schema_version":1, "page_count":1,
                "title":"CBX sample", "custom_name":"CBX sample"}
    index = {"index_version":1, "pages":[{"number":1,"path":"pages/000001.png"}]}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr("index.json", json.dumps(index))
        z.writestr("pages/000001.png", page)

def test_cbz_natural_sort_and_page_access(tmp_path):
    archive = tmp_path / "sample.cbz"
    make_cbz(archive)
    item = inspect_archive(archive)
    assert item["page_count"] == 3
    data, mime = get_page(tmp_path, "sample.cbz", 2)
    assert data.startswith(b"\x89PNG")
    assert mime == "image/png"

def test_cbx_native_manifest_and_page_access(tmp_path):
    archive = tmp_path / "sample.cbx"
    make_cbx(archive)
    item = inspect_archive(archive)
    assert item["format"] == "CBX"
    assert item["title"] == "CBX sample"
    data, _ = get_page(tmp_path, "sample.cbx", 1)
    assert data.startswith(b"\x89PNG")

def test_path_traversal_is_rejected(tmp_path):
    try:
        get_page(tmp_path, "../secret.cbz", 1)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("path traversal should be rejected")

def test_bad_archive_does_not_break_library_scan(tmp_path):
    (tmp_path / "broken.cbz").write_bytes(b"not a zip")
    good = tmp_path / "good.cbz"
    make_cbz(good)
    items = list_library(tmp_path)
    assert [item["filename"] for item in items] == ["good.cbz"]


def test_library_adds_folder_category_and_modified_time(tmp_path):
    folder = tmp_path / "Fate" / "Series"
    folder.mkdir(parents=True)
    archive = folder / "chapter 2.cbz"
    make_cbz(archive)
    item = list_library(tmp_path)[0]
    assert item["category"] == "Fate"
    assert item["folder"] == "Fate/Series"
    assert item["category_source"] == "folder"
    assert item["modified_at"] > 0
    assert item["last_page"] == 0
