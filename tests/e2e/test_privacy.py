"""The page must not send visitors' data to third parties it doesn't need.

Google's map is needed (and covered in the brief), but it only loads on the roof
step. The first screen talks to the app alone: no web fonts from Google (Inter is
served by the app) and no usage statistics (the brief rules out tracking).
"""

from urllib.parse import urlsplit

import pytest
from e2e_helpers import STREAMLIT_IDLE, block_outside
from playwright.sync_api import sync_playwright

FONT_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com"}


@pytest.fixture(scope="module")
def first_screen(app_url: str) -> dict:
    """Load the first screen; return the outside requests it tried and its fonts."""
    blocked: list[str] = []
    fonts_served: list[tuple[str, int]] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        block_outside(page, app_url, on_blocked=blocked.append)
        page.on(
            "response",
            lambda r: (
                fonts_served.append((urlsplit(r.url).path, r.status))
                if r.url.endswith(".woff2")
                else None
            ),
        )
        page.goto(app_url)
        page.get_by_role("button", name="Find my roof").wait_for()
        page.wait_for_function(STREAMLIT_IDLE)
        loaded_fonts = page.evaluate(
            """async () => {
                await document.fonts.ready;
                return [...document.fonts]
                    .filter(f => f.status === "loaded")
                    .map(f => f.family.replaceAll('"', ''));
            }"""
        )
        browser.close()
    return {"blocked": blocked, "fonts": loaded_fonts, "served": fonts_served}


def test_first_screen_contacts_only_the_app(first_screen: dict) -> None:
    hosts = sorted(
        {urlsplit(url).hostname or url[:30] for url in first_screen["blocked"]}
    )
    assert hosts == []


def test_no_request_to_google_fonts(first_screen: dict) -> None:
    font_requests = [
        url for url in first_screen["blocked"] if urlsplit(url).hostname in FONT_HOSTS
    ]
    assert font_requests == []


def test_inter_is_served_by_the_app(first_screen: dict) -> None:
    assert ("/app/static/fonts/InterVariable.woff2", 200) in first_screen["served"]
    assert "Inter" in first_screen["fonts"]
