from pathlib import Path
import re

def test_desktop_sidebar_is_sticky_inside_admin_grid_not_fixed():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    marker = "/* Desktop admin navigation: keep the sidebar in the grid"
    block = css[css.index(marker):]
    block = block[:block.index("@media(max-width:900px)")]
    assert "position:sticky;top:0;align-self:start" in block
    assert "position:fixed" not in block
    assert ".admin-main{grid-column:auto;margin-left:0;min-width:0}" in block

def test_mobile_sidebar_override_still_applies():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    mobile = css[css.index("@media(max-width:700px){", css.index("/* Desktop admin navigation")):]
    assert "#admin-view .admin-sidebar{" in mobile
    assert "position:static!important" in mobile
