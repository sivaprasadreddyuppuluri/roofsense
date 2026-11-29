"""Shared by the browser tests: the running app (fixture) and browser helpers.

The `app_url` fixture starts the real RoofSense app with Google faked: Google's
server APIs are answered from fictional fixtures (fake_google/), and
`block_outside` makes the browser abort every request that isn't to the app, so
the tests need no API keys and no network.

Loaded as a pytest plugin (see pyproject.toml), so all browser tests share one
app. Not a conftest.py: the unit tests import `conftest` by name, and a second
conftest.py would shadow theirs.
"""

import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import FloatRect, Locator, Page, Route
from playwright.sync_api import TimeoutError as PlaywrightTimeout

ADMIN_PASSWORD = "test-password"

# Streamlit has finished a rerun: nothing marked stale, no "Running..." indicator.
STREAMLIT_IDLE = """() =>
    !document.querySelector('[data-stale="true"]') &&
    !document.querySelector('[data-testid="stStatusWidget"]')"""

ROOT = Path(__file__).parents[2]
APP = ROOT / "src" / "roofsense" / "app.py"
FAKE_GOOGLE = Path(__file__).with_name("fake_google")
STARTUP_TIMEOUT_S = 30
FAKE_GOOGLE_MARKER = (
    "fake Google APIs active"  # printed by fake_google/sitecustomize.py
)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def app_database_url(tmp_path_factory: pytest.TempPathFactory) -> str:
    """The app's database, so tests can seed fictional enquiries directly."""
    return f"sqlite:///{tmp_path_factory.mktemp('db') / 'test.db'}"


@pytest.fixture(scope="session")
def app_url(
    tmp_path_factory: pytest.TempPathFactory, app_database_url: str
) -> Iterator[str]:
    port = _free_port()
    tmp = tmp_path_factory.mktemp("app")
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(
            p for p in (str(FAKE_GOOGLE), os.environ.get("PYTHONPATH")) if p
        ),
        "GOOGLE_MAPS_API_KEY": "fake-server-key",
        "GOOGLE_MAPS_BROWSER_KEY": "fake-browser-key",
        "DATABASE_URL": app_database_url,
        "ACCOUNT_MANAGER_PASSWORD": ADMIN_PASSWORD,
    }
    log = tmp / "streamlit.log"
    with log.open("w") as out:
        server = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", str(APP)]
            + ["--server.headless", "true", "--server.port", str(port)],
            cwd=ROOT,  # Streamlit reads .streamlit/config.toml from here
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
        )
    url = f"http://localhost:{port}"
    try:
        _wait_until_up(server, url, log)
        if FAKE_GOOGLE_MARKER not in log.read_text():
            pytest.fail(f"Fake Google APIs did not load:\n{log.read_text()}")
        yield url
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


def _wait_until_up(server: subprocess.Popen, url: str, log: Path) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while time.monotonic() < deadline:
        if server.poll() is not None:
            pytest.fail(f"The app exited on startup:\n{log.read_text()}")
        try:
            if httpx.get(f"{url}/_stcore/health", timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    pytest.fail(
        f"The app did not start within {STARTUP_TIMEOUT_S} s:\n{log.read_text()}"
    )


def block_outside(
    page: Page, app_url: str, on_blocked: Callable[[str], None] | None = None
) -> None:
    """Offline and deterministic: abort every request that isn't to the app."""

    def handle(route: Route) -> None:
        url = route.request.url
        if url == app_url or url.startswith(app_url + "/"):
            route.continue_()
        else:
            if on_blocked:
                on_blocked(url)
            route.abort()

    page.route("**/*", handle)


def click_until(page: Page, button: Locator, shows: Locator, attempts: int = 3) -> None:
    """Click a button that moves the app on, until what it should show appears.

    On a slow machine (CI) a click can land while Streamlit is still redrawing
    the page and get lost. Then wait for the redraw and click again. If the
    result never appears, the last wait fails with Playwright's own message.
    """
    for _ in range(attempts - 1):
        page.wait_for_function(STREAMLIT_IDLE)
        button.click()
        try:
            shows.wait_for(timeout=10_000)
            return
        except PlaywrightTimeout:
            continue  # the click was lost: try again
    page.wait_for_function(STREAMLIT_IDLE)
    button.click()
    shows.wait_for()


def press_until(
    page: Page, target: Locator, key: str, shows: Locator, attempts: int = 3
) -> None:
    """Focus an element and press a key until what it should show appears.

    The keyboard twin of click_until: a key press that lands while Streamlit is
    still redrawing gets lost the same way. Only for keys that are safe to repeat
    once they took effect (Space on a radio, Enter on a button that moves on).
    """
    for _ in range(attempts - 1):
        page.wait_for_function(STREAMLIT_IDLE)
        target.focus()
        page.keyboard.press(key)
        try:
            shows.wait_for(timeout=10_000)
            return
        except PlaywrightTimeout:
            continue  # the key press was lost: try again
    page.wait_for_function(STREAMLIT_IDLE)
    target.focus()
    page.keyboard.press(key)
    shows.wait_for()


def box_of(page: Page, element: Locator) -> FloatRect:
    """Where an element is on screen, measured once the page has settled.

    A redraw replaces elements for a moment, and bounding_box() then returns
    None. Waiting for Streamlit and for the element first avoids that.
    """
    page.wait_for_function(STREAMLIT_IDLE)
    element.wait_for()
    box = element.bounding_box()
    assert box, f"{element} has no box"
    return box
