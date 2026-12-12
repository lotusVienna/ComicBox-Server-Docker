from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def test_back_button_is_disabled_only_without_an_in_app_parent():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'const folderDepth=String(state.folder||"").split("/").filter(Boolean).length;' in app
    assert '(libraryVisible&&folderDepth>0)' in app
    assert 'button.disabled=disabled;' in app


def test_folder_navigation_refreshes_back_button_state():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'pick.onclick=()=>{state.folder=node.path;' in app
    assert 'updateGlobalBackButton();' in app


def test_render_library_refreshes_back_button_state():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    start = app.index("function renderLibrary(){")
    end = app.find("function getScrollStep", start + 1)
    assert end > start
    assert "updateGlobalBackButton();" in app[start:end]
