from pathlib import Path


def test_admin_return_closes_admin_before_browser_history_fallback():
    app = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    handler_start = app.index('$("global-back").onclick=')
    handler_end = app.index(';$("start-reading")', handler_start)
    handler = app[handler_start:handler_end]

    admin_guard = 'if(!$("admin-view").hidden){closeAdmin();return}'
    assert admin_guard in handler
    assert handler.index(admin_guard) < handler.index('window.history.back()')


def test_app_script_cache_version_was_bumped_for_admin_return_fix():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert "admin-back-library-v1.9.4c" in html
