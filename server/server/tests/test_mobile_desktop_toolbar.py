from pathlib import Path

WEB = Path(__file__).parents[1] / "web"

def test_desktop_sort_select_contains_only_regular_sorting():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    select = html.split('<select id="sort"', 1)[1].split('</select>', 1)[0]
    assert 'value="title"' in select
    assert 'value="pages"' in select
    assert 'value="pages-asc"' in select
    assert 'value="recent"' not in select
    assert 'value="reading"' not in select

def test_mobile_menu_keeps_recent_options():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'data-sort="recent"' in html
    assert 'data-sort="reading"' in html

def test_toolbar_sticky_only_on_desktop_and_mobile_sort_compact():
    css = (WEB / "style.css").read_text(encoding="utf-8")
    assert '@media(min-width:851px)' in css
    assert '.toolbar{position:sticky;top:0' in css
    assert '.mobile-sort{flex:0 0 142px;width:142px;margin-left:auto}' in css

def test_header_actions_have_equal_dimensions():
    css = (WEB / "style.css").read_text(encoding="utf-8")
    assert '.header-action-button{width:42px;height:42px;min-width:42px;flex:0 0 42px' in css
