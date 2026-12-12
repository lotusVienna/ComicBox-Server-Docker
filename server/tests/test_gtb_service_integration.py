import asyncio
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from app import main
from app.main import app


class FakeResponse:
    status_code = 200
    text = '{"service":"gallerytocbx","api_version":"1"}'
    def json(self):
        return {"service": "gallerytocbx", "api_version": "1"}


class FakeClient:
    calls = []
    def __init__(self, *args, **kwargs):
        pass
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        return False
    async def get(self, url, headers=None):
        self.calls.append((url, headers))
        return FakeResponse()
    async def request(self, method, url, params=None, json=None, headers=None):
        self.calls.append((method, url, headers))
        return FakeResponse()


def test_gtb_pairing_uses_documented_v1_health_endpoint(monkeypatch):
    FakeClient.calls = []
    monkeypatch.setattr(main.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(main.admin_gtb_test({"base_url": "http://gallerytocbx:8781/", "token": "T" * 40}))
    assert result["valid"] is True
    assert FakeClient.calls[-1] == (
        "http://gallerytocbx:8781/api/v1/health",
        {"X-GTB-Service-Token": "T" * 40},
    )


def test_gtb_pairing_ui_has_password_input_and_never_renders_saved_token():
    client = TestClient(app)
    page = client.get("/").text
    script = client.get("/app.js").text
    assert 'id="gtb-service-token" type="password"' in page
    assert 'id="gtb-service-url"' in page
    assert 'id="gtb-test-connection"' in page
    assert 'id="gtb-save-connection"' in page
    assert 'id="gtb-disconnect"' in page
    assert '"/api/admin/gtb/connection"' in script
    assert '"/api/admin/gtb/connect"' in script
    assert '$("gtb-service-token").value=data.token' not in script
    assert '$("gtb-service-token").value=""' in script


def test_gtb_connection_status_does_not_return_token(monkeypatch):
    monkeypatch.setattr(main.security, "get_gtb_connection", lambda: {
        "base_url": "http://gallerytocbx:8781", "token": "SECRET" * 8,
        "connected_at": 1, "last_checked_at": 2, "status": "connected",
    })
    result = asyncio.run(main.admin_gtb_connection())
    assert result["paired"] is True
    assert "token" not in result
    assert "SECRET" not in str(result)


def test_gallery_requests_require_explicit_saved_pairing(monkeypatch):
    monkeypatch.setattr(main.security, "get_gtb_connection", lambda: None)
    import pytest
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        asyncio.run(main._gallery_request("GET", "/api/v1/state"))
    assert exc.value.status_code == 503
    assert "配对" in exc.value.detail


def test_gallery_request_uses_saved_token_and_v1_route(monkeypatch):
    FakeClient.calls = []
    monkeypatch.setattr(main.security, "get_gtb_connection", lambda: {
        "base_url": "http://gallerytocbx:8781", "token": "S" * 40,
    })
    monkeypatch.setattr(main.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(main._gallery_request("GET", "/api/v1/state"))
    assert result["api_version"] == "1"
    assert FakeClient.calls[-1] == (
        "GET", "http://gallerytocbx:8781/api/v1/state",
        {"X-GTB-Service-Token": "S" * 40},
    )


def test_gtb_pairing_refreshes_gallery_state_after_save():
    app_js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'await loadGtbConnection();await loadGalleryState();' in app_js
    assert 'loadGtbConnection().then(()=>loadGalleryState())' in app_js


def test_gtb_pairing_buttons_share_dimensions_and_feedback_styles():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    for button_id in ("gtb-test-connection", "gtb-save-connection", "gtb-disconnect"):
        assert f'id="{button_id}"' in html
        assert f"#{button_id}" in css
    assert "width:112px;min-width:112px;height:38px" in css
    assert "@keyframes gtb-button-spin" in css


def test_gtb_pairing_scripts_use_cache_busted_v121_asset():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert "gtb-token-v1.8" in html


def test_gallery_state_preserves_gtb_configured_save_directory():
    source = (Path(__file__).parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    assert 'data["settings"]["gtbSaveDir"] = gtb_save_dir' in source
    assert 'data["settings"]["saveDir"] = _sidecar_to_gallery(gtb_save_dir)' in source


def test_gallery_ui_uses_gtb_settings_and_has_no_local_output_picker():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    app_js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert "<h2>设置预览</h2>" in html
    assert 'id="gallery-output-path"' not in html
    assert 'id="gallery-browse-output"' not in html
    assert 'id="gallery-save-settings"' not in html
    assert 'gallerySettings.gtbSaveDir' in app_js
    assert 'saveGallerySettings()' not in app_js


def test_gallery_output_path_is_not_sent_from_browser_on_job_creation():
    app_js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'body:JSON.stringify({url})' in app_js
    assert 'gallery-output-path' not in app_js


def test_gtb_connection_is_in_modal_not_inline_with_download_controls():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="open-gtb-settings"' in html
    assert 'id="gtb-settings-modal"' in html
    assert html.index('id="gtb-settings-modal"') < html.index('id="gtb-service-url"')
    assert html.index('id="gallery-url"') < html.index('id="open-gtb-settings"')
    assert html.count('id="gtb-service-url"') == 1
    assert html.count('id="gtb-connection-status"') == 1


def test_online_import_tooltip_and_header_demo_label_removed():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'data-tooltip=' in html
    assert 'UI 预览 · 暂无实际操作' not in html
    assert '},1000);' in js
    assert 'tip.remove()' in js


def test_gallery_queue_shows_idle_message_when_no_download_is_running():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'id="gallery-queue-activity"' in html
    assert '目前没有下载任务运行，队列处于空闲状态' in js


def test_online_intro_card_removed_and_rich_tooltip_replaces_it():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'admin-online-intro' not in html
    assert 'admin-online-tooltip-card' in js
    for label in ("在线画廊导入", "元数据提取", "断点续传", "限流等待", "CBX 自动打包"):
        assert label in js
    assert '},1000);' in js


def test_add_task_status_is_not_an_initial_loading_placeholder():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="gallery-add-message" class="admin-settings-message" role="status">正在读取导入服务状态' not in html
    assert '任务进度和下载状态会显示在下方队列' in html


def test_running_job_fallback_message_does_not_say_waiting_for_processing():
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'job.status==="running"?"GTB 正在执行下载任务。"' in js
    assert 'msg.textContent=job.message||fallbackMessage' in js
    assert 'job.message||"等待处理"' not in js


def test_gtb_modal_fields_and_actions_have_polished_equal_sizing():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert '.admin-gtb-modal .admin-queue-tools button' in css
    assert 'width:112px;min-width:112px;height:38px' in css
    assert '.admin-gtb-modal .admin-gallery-settings-grid input:focus' in css


def test_service_status_polling_survives_removal_of_intro_banner():
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'const serviceStatus=$("gallery-service-status");if(serviceStatus)serviceStatus.textContent=' in js
    assert 'let galleryServiceConnected=false;' in js


def test_gtb_modal_buttons_are_compact_and_hover_tooltip_delay_is_one_second():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'width:88px;min-width:88px;height:32px' in css
    assert '},1000);' in js
    assert '},2000);' not in js


def test_gtb_modal_buttons_use_slightly_smaller_dimensions():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert 'width:88px;min-width:88px;height:32px' in css


def test_gtb_saved_token_message_has_spacing_below_actions():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert '.admin-gtb-modal #gtb-connection-message{margin-top:13px}' in css


def test_admin_sidebar_uses_sticky_grid_and_demo_label_removed():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert '<small>演示界面</small>' not in html
    assert 'position:sticky;top:0;align-self:start;width:230px;\n height:calc(100dvh - 62px)' in css
    assert '.admin-main{grid-column:auto;margin-left:0;min-width:0}' in css
    assert '.admin-sidebar-bottom{\n position:relative;flex:0 0 auto;bottom:auto;' in css


def test_library_table_removes_view_action_and_adds_page_size_choices():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'id="admin-library-page-size"' in html
    for value in ('value="30"', 'value="50"', 'value="100"'):
        assert value in html
    assert 'id="admin-library-prev"' in html
    assert 'id="admin-library-next"' in html
    assert 'button.textContent="查看"' not in js
    assert 'button.textContent="编辑信息"' not in js
    assert 'edit.textContent="编辑信息"' in js


def test_library_pagination_slices_current_page_and_resets_after_filter_change():
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert 'items.slice(start,start+adminLibraryPageSize)' in js
    assert 'const setLibraryPageSize=value=>{adminLibraryPageSize=Number(value)||30;adminLibraryPage=1;renderAdminLibrary()}' in js
    assert 'adminLibraryPage++' in js
    assert 'adminLibraryPage--' in js


def test_library_pagination_controls_are_rendered_at_top_and_bottom():
    html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    js = (Path(__file__).parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    for control_id in (
        "admin-library-page-size-top", "admin-library-prev-top",
        "admin-library-next-top", "admin-library-page-indicator-top",
        "admin-library-page-size", "admin-library-prev",
        "admin-library-next", "admin-library-page-indicator",
    ):
        assert f'id="{control_id}"' in html
    assert '["admin-library-page-indicator","admin-library-page-indicator-top"]' in js
    assert '$("admin-library-page-size-top").value=String(adminLibraryPageSize)' in js
    assert '$("admin-library-prev-top").onclick=goLibraryPrev' in js
    assert '$("admin-library-next-top").onclick=goLibraryNext' in js


def test_library_pagination_styles_have_consistent_dark_select_and_buttons():
    css = (Path(__file__).parents[1] / "web" / "style.css").read_text(encoding="utf-8")
    assert '.admin-library-pagination select{' in css
    assert 'appearance:none' in css
    assert '.admin-library-pagination button:hover:not(:disabled)' in css
    assert '.admin-library-pagination-top{margin-left:auto}' in css
