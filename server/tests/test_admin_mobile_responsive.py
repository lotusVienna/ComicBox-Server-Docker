from pathlib import Path

def test_mobile_admin_uses_full_width_horizontal_navigation():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert "#admin-view .admin-sidebar{\n    position:static!important" in css
    assert "flex-direction:row!important" in css
    assert "#admin-view .admin-main{display:block!important;width:100%;min-width:0;margin:0!important" in css

def test_mobile_dashboard_cards_and_content_are_responsive():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert "#admin-view .admin-stat-grid{grid-template-columns:repeat(2,minmax(0,1fr))" in css
    assert "#admin-view .admin-dashboard-grid{grid-template-columns:minmax(0,1fr)" in css
    assert "#admin-view .admin-table{min-width:620px}" in css
    assert "@media(max-width:390px)" in css

def test_mobile_stylesheet_cache_is_busted():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert "/style.css?v=admin-scroll-container-v1.9.4a" in html
