from pathlib import Path

import pytest
from fastapi import HTTPException

from app import main


def configure_gallery_roots(monkeypatch, tmp_path: Path):
    staging = tmp_path / "staging"
    (staging / "nested").mkdir(parents=True)
    imports = tmp_path / "ComicBox-Imports"
    imports.mkdir()
    monkeypatch.setattr(main, "_GALLERY_STAGING_ROOT", staging)
    monkeypatch.setattr(main, "_GALLERY_IMPORT_ROOT", imports)
    return staging, imports


def test_gallery_picker_maps_only_staging(monkeypatch, tmp_path):
    staging, _ = configure_gallery_roots(monkeypatch, tmp_path)
    resolved, sidecar = main._gallery_to_sidecar(str(staging))
    assert resolved == staging
    assert sidecar == "/staging"

    resolved, sidecar = main._gallery_to_sidecar(str(staging / "nested"))
    assert resolved == staging / "nested"
    assert sidecar == "/staging/nested"


def test_gallery_picker_rejects_paths_outside_staging(monkeypatch, tmp_path):
    staging, _ = configure_gallery_roots(monkeypatch, tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(HTTPException) as exc:
        main._gallery_to_sidecar(str(outside))
    assert exc.value.status_code == 400


def test_sidecar_paths_are_presented_as_staging_paths(monkeypatch, tmp_path):
    staging, _ = configure_gallery_roots(monkeypatch, tmp_path)
    assert main._sidecar_to_gallery("/staging") == str(staging)
    assert main._sidecar_to_gallery("/staging/nested/book.cbx") == str(staging / "nested" / "book.cbx")


def test_completed_cbx_is_promoted_only_from_staging(monkeypatch, tmp_path):
    staging, imports = configure_gallery_roots(monkeypatch, tmp_path)
    import zipfile
    source = staging / "book.cbx"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("manifest.json", "{}")
        archive.writestr("index.json", "{}")
    promoted = main._promote_gallery_output(str(source))
    assert promoted == str(imports / "book.cbx")
    assert (imports / "book.cbx").is_file()

    outside = tmp_path / "outside.cbx"
    with zipfile.ZipFile(outside, "w") as archive:
        archive.writestr("manifest.json", "{}")
    assert main._promote_gallery_output(str(outside)) is None
