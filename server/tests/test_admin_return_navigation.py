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
    assert "system-logs-v1" in html


def test_opening_admin_from_library_refreshes_global_back_button_state():
    app = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    start = app.index("function openAdmin()")
    end = app.index("function closeAdmin()", start)
    assert "updateGlobalBackButton()" in app[start:end]


def test_gallery_queue_has_bounded_pagination():
    root = Path(__file__).parents[1]
    app = (root / "web" / "app.js").read_text(encoding="utf-8")
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    assert "GALLERY_QUEUE_PAGE_SIZE=10" in app
    assert "galleryJobs.slice((galleryQueuePage-1)*GALLERY_QUEUE_PAGE_SIZE" in app
    assert 'id="gallery-queue-pagination"' in html


def test_admin_typography_and_directory_icon_alignment():
    root = Path(__file__).parents[1]
    css = (root / "web" / "style.css").read_text(encoding="utf-8")
    assert "#admin-view .admin-nav button" in css
    assert "font-size:16px" in css
    assert "grid-template-columns:30px minmax(0,1fr) 18px" in css


def test_directory_folder_name_font_is_at_least_16px():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert "#admin-view .admin-folder-open span:nth-child(2){font-size:16px" in css


def test_admin_navigation_uses_redrawn_svg_icons():
    root = Path(__file__).parents[1]
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    css = (root / "web" / "style.css").read_text(encoding="utf-8")
    assert html.count('class="admin-nav-icon admin-icon-') == 8
    assert 'admin-nav-icon svg' in css
    assert 'width:21px;height:21px' in css
