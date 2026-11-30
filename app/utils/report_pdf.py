"""与 Vue 预览共用排版组件；浏览器仅能读取打包资源，不携带登录凭据。"""

import asyncio
import mimetypes
import shutil
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import unquote, urlparse

from app.core.config import get_settings
from app.core.exceptions import AppError

EXPORT_SLOT = BoundedSemaphore(1)
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


async def _render(payload, settings):
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        executable = (
            settings.pdf_browser_path or shutil.which("google-chrome") or shutil.which("chromium")
        )
        browser = await playwright.chromium.launch(
            headless=True, executable_path=executable or None, args=["--disable-dev-shm-usage"]
        )
        try:
            page = await browser.new_page()

            async def local_asset(route):
                url = urlparse(route.request.url)
                relative = unquote(url.path).lstrip("/")
                path = (DIST / relative).resolve()
                allowed = url.hostname == "report.local" and (
                    relative == "report-print.html" or relative.startswith(("assets/", "fonts/"))
                )
                if not allowed or not path.is_relative_to(DIST.resolve()) or not path.is_file():
                    await route.abort()
                    return
                await route.fulfill(
                    body=path.read_bytes(),
                    content_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                )

            await page.route("**/*", local_asset)
            await page.goto("http://report.local/report-print.html", wait_until="load")
            await page.wait_for_function('typeof window.renderReport === "function"')
            await page.evaluate("payload => window.renderReport(payload)", payload)
            await page.wait_for_function("window.reportReady === true")
            return await page.pdf(
                format="A4",
                print_background=True,
                prefer_css_page_size=True,
                display_header_footer=True,
                header_template="<span></span>",
                footer_template='<div style="font-size:9px;color:#71817c;width:100%;text-align:center">ResearchFlow · <span class="pageNumber"></span> / <span class="totalPages"></span></div>',
            )
        finally:
            try:
                await asyncio.wait_for(browser.close(), timeout=5)
            except Exception:
                pass


def render_pdf(text, metadata=None):
    """同步 Service 入口；asyncio.wait_for 对整个渲染设置超时，而非单个步骤。"""
    from playwright.async_api import Error as BrowserError
    from playwright.async_api import TimeoutError as BrowserTimeout

    if not (DIST / "report-print.html").is_file():
        raise AppError(503, "报告排版资源尚未构建，请先执行前端 npm run build")
    if not EXPORT_SLOT.acquire(timeout=2):
        raise AppError(503, "报告导出繁忙，请稍后重试")
    try:
        settings = get_settings()

        async def bounded():
            return await asyncio.wait_for(
                _render({"markdown": text, **(metadata or {})}, settings),
                timeout=settings.pdf_timeout_seconds,
            )

        return asyncio.run(bounded())
    except (TimeoutError, BrowserTimeout) as exc:
        raise AppError(504, "PDF 排版超时，请稍后重试") from exc
    except BrowserError as exc:
        raise AppError(503, "报告排版服务暂不可用，请稍后重试或联系管理员") from exc
    finally:
        EXPORT_SLOT.release()
