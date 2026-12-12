from pathlib import Path

def test_desktop_sidebar_has_viewport_height_below_global_header():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    marker = "/* Desktop admin navigation: keep the sidebar in the grid"
    block = css[css.index(marker):]
    block = block[:block.index("@media(max-width:900px)")]
    assert "height:calc(100dvh - 62px)" in block
    assert "display:flex;flex-direction:column;overflow:hidden" in block
    assert ".admin-nav{\n flex:1 1 auto;min-height:0;overflow-y:auto" in block

def test_service_status_footer_is_not_sticky_overlay():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    marker = "/* Desktop admin navigation: keep the sidebar in the grid"
    block = css[css.index(marker):]
    block = block[:block.index("@media(max-width:900px)")]
    assert ".admin-sidebar-bottom{\n position:relative;flex:0 0 auto;bottom:auto;" in block
    assert "margin-top:auto;padding:14px 10px 8px" in block

def test_mobile_horizontal_navigation_override_is_preserved():
    css = (Path(__file__).parents[1] / "server" / "web" / "style.css").read_text(encoding="utf-8") if False else (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    mobile = css[css.index("@media(max-width:700px){", css.index("/* Desktop admin navigation")):]
    assert "#admin-view .admin-sidebar{" in mobile
    assert "position:static!important" in mobile
