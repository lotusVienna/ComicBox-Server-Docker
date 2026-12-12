from pathlib import Path


def test_global_back_tracks_library_folder_navigation_and_never_uses_browser_history():
    root = Path(__file__).parents[1]
    app = (root / "web" / "app.js").read_text(encoding="utf-8")

    state_start = app.index("function updateGlobalBackButton()")
    state_end = app.index("function show(", state_start)
    button_state = app[state_start:state_end]
    assert 'const hasLibraryParent=libraryVisible&&state.view==="all"&&Boolean(state.folder)' in button_state
    assert 'const folderDepth=String(state.folder||"").split("/").filter(Boolean).length;' in button_state
    assert '(libraryVisible&&folderDepth>0)' in button_state
    assert 'button.disabled=disabled;' in button_state
    assert 'button.setAttribute("aria-disabled",String(disabled))' in button_state

    render_start = app.index("function renderLibrary()")
    render_end = app.index("async function checkHealth()", render_start)
    render_library = app[render_start:render_end]
    assert "updateGlobalBackButton()" in render_library
    assert 'card.onclick=()=>{state.folder=folder' in render_library

    handler_start = app.index('$ ("global-back").onclick='.replace(" ", ""))
    handler_end = app.index(';$("start-reading")', handler_start)
    handler = app[handler_start:handler_end]
    assert 'if($("global-back").disabled)return' in handler
    assert 'if(!$("admin-view").hidden){closeAdmin();return}' in handler
    assert 'if(!$("reader-view").hidden){state.observer?.disconnect();show("detail-view");return}' in handler
    assert 'if(!$("detail-view").hidden){show("library-view");return}' in handler
    assert 'state.view==="all"&&state.folder' in handler
    assert "window.history.back()" not in handler


def test_app_script_cache_version_was_bumped_for_navigation_fix():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert "library-navigation-back-v1.9.4h" in html
