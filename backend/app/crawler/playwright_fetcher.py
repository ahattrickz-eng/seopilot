"""Module: playwright_fetcher.
Headless Chromium fetcher for JS-rendered pages and fallback crawling.
"""

from playwright.sync_api import sync_playwright

from app.config.settings import settings

BLOCKED_RESOURCE_TYPES = {"image", "media", "font"}


def fetch_page_with_playwright(url: str):
    """Render a page in headless Chromium while blocking heavy media assets."""
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                locale="en-US",
            )
            page = context.new_page()

            # Block heavy binaries (images/fonts/media) so DOM stays complete but loads fast
            page.route(
                "**/*",
                lambda route: (
                    route.abort()
                    if route.request.resource_type in BLOCKED_RESOURCE_TYPES
                    else route.continue_()
                ),
            )

            response = page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=settings.CRAWL_TIMEOUT_SECONDS * 1000,
            )

            try:
                page.wait_for_load_state("networkidle", timeout=4000)
            except Exception:
                page.wait_for_timeout(800)

            html = page.content()
            status_code = response.status if response else None
            final_url = page.url

            context.close()
            browser.close()

            return {
                "url": final_url,
                "status_code": status_code,
                "html": html,
                "content_type": "text/html",
            }

    except Exception as error:
        return {
            "url": url,
            "status_code": None,
            "html": "",
            "content_type": "",
            "error": str(error),
        }
