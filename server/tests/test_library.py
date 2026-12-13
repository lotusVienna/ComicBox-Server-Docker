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


def _write_cbx_with_index(path: Path, index: dict, *, extra_entries=()):
    page = image_bytes()
    manifest = {"format": "CBX", "schema_version": 1, "page_count": len(index.get("pages", [])),
                "title": "CBX test", "custom_name": "CBX test"}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("index.json", json.dumps(index))
        archive.writestr("pages/000001.png", page)
        for name, payload in extra_entries:
            archive.writestr(name, payload)


def test_cbx_rejects_unsupported_index_version(tmp_path):
    archive = tmp_path / "unsupported-index.cbx"
    _write_cbx_with_index(archive, {"index_version": 2, "pages": [{"number": 1, "path": "pages/000001.png"}]})
    try:
        inspect_archive(archive)
    except ValueError as exc:
        assert "CBX_INDEX_UNSUPPORTED" in str(exc)
    else:
        raise AssertionError("unsupported index version must be rejected")


def test_cbx_rejects_non_contiguous_or_duplicate_page_numbers(tmp_path):
    archive = tmp_path / "bad-numbering.cbx"
    _write_cbx_with_index(archive, {"index_version": 1, "pages": [
        {"number": 2, "path": "pages/000001.png"}
    ]})
    try:
        inspect_archive(archive)
    except ValueError as exc:
        assert "page numbering" in str(exc)
    else:
        raise AssertionError("page numbering must start at 1")


def test_cbx_rejects_duplicate_page_paths(tmp_path):
    archive = tmp_path / "duplicate-page-path.cbx"
    _write_cbx_with_index(archive, {"index_version": 1, "pages": [
        {"number": 1, "path": "pages/000001.png"},
        {"number": 2, "path": "pages/000001.png"}
    ]})
    try:
        inspect_archive(archive)
    except ValueError as exc:
        assert "duplicate page path" in str(exc)
    else:
        raise AssertionError("duplicate page paths must be rejected")


def test_cbx_rejects_noncanonical_or_traversal_page_paths(tmp_path):
    for name in ("pages/../secret.png", "pages//000001.png", "pages\\000001.png", "/pages/000001.png"):
        archive = tmp_path / "bad-path.cbx"
        _write_cbx_with_index(archive, {"index_version": 1, "pages": [{"number": 1, "path": name}]})
        try:
            inspect_archive(archive)
        except ValueError as exc:
            assert "page path" in str(exc)
        else:
            raise AssertionError(f"unsafe page path accepted: {name}")


def test_cbx_rejects_duplicate_zip_member_names(tmp_path):
    archive = tmp_path / "duplicate-zip-entry.cbx"
    page = image_bytes()
    manifest = {"format": "CBX", "schema_version": 1, "page_count": 1, "title": "x"}
    index = {"index_version": 1, "pages": [{"number": 1, "path": "pages/000001.png"}]}
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr("index.json", json.dumps(index))
        z.writestr("pages/000001.png", page)
        z.writestr("pages/000001.png", page)
    try:
        inspect_archive(archive)
    except ValueError as exc:
        assert "ZIP_DUPLICATE_ENTRY" in str(exc)
    else:
        raise AssertionError("duplicate ZIP member must be rejected")


def test_cbx_archive_expansion_limit_is_enforced(tmp_path):
    from app.library import _validate_archive
    archive = tmp_path / "large-member.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("payload.bin", b"x" * 1024)
    with zipfile.ZipFile(archive) as z:
        try:
            _validate_archive(z.infolist(), max_member_bytes=100, max_total_bytes=1000)
        except ValueError as exc:
            assert "ZIP_LIMIT_EXCEEDED" in str(exc)
        else:
            raise AssertionError("oversized member must be rejected")


def test_large_animated_member_is_allowed_by_default_limit():
    from app.library import _validate_archive, MAX_ZIP_MEMBER_BYTES, MAX_ZIP_TOTAL_BYTES
    info = zipfile.ZipInfo("pages/animated.webp")
    info.file_size = 300 * 1024 * 1024  # larger than the old 256 MiB cap
    info.compress_size = 20 * 1024 * 1024
    assert _validate_archive([info]) == {"pages/animated.webp"}
    assert MAX_ZIP_MEMBER_BYTES == 1024 * 1024 * 1024
    assert MAX_ZIP_TOTAL_BYTES == 8 * 1024 * 1024 * 1024


def test_large_archive_still_respects_member_and_total_limits():
    from app.library import _validate_archive
    member = zipfile.ZipInfo("pages/huge.gif")
    member.file_size = 1024 * 1024 * 1024 + 1
    member.compress_size = 1
    try:
        _validate_archive([member])
    except ValueError as exc:
        assert "ZIP_LIMIT_EXCEEDED" in str(exc)
    else:
        raise AssertionError("member limit must remain enforced")

    a = zipfile.ZipInfo("pages/a.gif")
    b = zipfile.ZipInfo("pages/b.gif")
    a.file_size = 5 * 1024 * 1024 * 1024
    b.file_size = 4 * 1024 * 1024 * 1024
    a.compress_size = b.compress_size = 1
    try:
        _validate_archive([a, b])
    except ValueError as exc:
        assert "ZIP_LIMIT_EXCEEDED" in str(exc)
    else:
        raise AssertionError("total expansion limit must remain enforced")
