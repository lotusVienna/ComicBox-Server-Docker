from pathlib import Path


def test_global_back_is_disabled_on_library_root_and_never_uses_browser_history():
    app = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    show_start = app.index("function updateGlobalBackButton()")
    show_end = app.index("function saveSnapshot()", show_start)
    visibility = app[show_start:show_end]
    assert 'const onLibraryRoot=!$("library-view").hidden&&!state.folder' in visibility
    assert 'button.disabled=onLibraryRoot' in visibility
    assert 'button.setAttribute("aria-disabled",String(onLibraryRoot))' in visibility

    handler_start = app.index('$("global-back").onclick=')
    handler_end = app.index(';$("start-reading")', handler_start)
    handler = app[handler_start:handler_end]
    assert 'if($("global-back").disabled)return' in handler
    assert 'if(!$("admin-view").hidden){closeAdmin();return}' in handler
    assert 'if(!$("reader-view").hidden){state.observer?.disconnect();show("detail-view");return}' in handler
    assert 'if(!$("detail-view").hidden){show("library-view");return}' in handler
    assert 'if(!$("library-view").hidden&&state.folder)' in handler
    assert "window.history.back()" not in handler


def test_app_script_cache_version_was_bumped_for_back_button_state_fix():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert "admin-back-button-state-v1.9.4e" in html
