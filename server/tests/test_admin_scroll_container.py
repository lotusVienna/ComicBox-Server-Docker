from pathlib import Path

def test_desktop_admin_uses_fixed_viewport_shell():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert "#admin-view.admin-page{\n    position:fixed!important;top:62px;left:0;right:0;bottom:0;" in css
    assert "overflow:hidden!important;" in css
    assert "#admin-view .admin-main{\n    grid-column:auto!important;margin:0!important;" in css
    assert "overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;" in css

def test_sidebar_footer_is_outside_the_main_scroll_region():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert "#admin-view .admin-sidebar{\n    position:relative!important" in css
    assert "#admin-view .admin-sidebar-bottom{\n    position:relative!important;bottom:auto!important;flex:0 0 auto;margin-top:auto;" in css

def test_mobile_layout_is_not_changed_by_desktop_scroll_shell():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert "@media(min-width:701px){" in css
    assert "@media(max-width:700px){" in css
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert "style.css?v=admin-scroll-container-v1.9.4a" in html
