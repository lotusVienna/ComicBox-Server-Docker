from pathlib import Path

def test_hidden_admin_view_is_never_overridden_by_layout_display():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert "#admin-view.admin-page[hidden]{\n  display:none!important;" in css

def test_desktop_scroll_shell_only_activates_when_admin_is_active():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert "html:has(body.admin-active)" in css
    assert "body.admin-active .topbar" in css
    assert "html:has(#admin-view.admin-page)," not in css

def test_stylesheet_cache_version_was_bumped():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert "admin-scroll-container-v1.9.4a" in html
