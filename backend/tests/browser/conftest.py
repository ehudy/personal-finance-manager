"""A real browser for the tests of the finished interface."""

import os
from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, ConsoleMessage, Dialog, Page, expect, sync_playwright

from interface import go_to
from pfm.api.interface import WEB


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    """An installed Chrome, so that nothing has to be downloaded, or the one named in PFM_TEST_BROWSER."""
    assert WEB.exists(), "build the interface first: see DEVELOPMENT.md"
    name = os.environ.get("PFM_TEST_BROWSER", "chrome")
    with sync_playwright() as playwright:
        if name in {"webkit", "firefox"}:
            browser = getattr(playwright, name).launch()
        else:
            browser = playwright.chromium.launch(channel=name)
        yield browser
        browser.close()


@pytest.fixture
def page(browser: Browser) -> Iterator[Page]:
    """Every test fails if a dialog of the browser itself appears, such as alert() or "Leave site?"."""
    context = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-GB")
    dialogs: list[str] = []

    def refuse(dialog: Dialog) -> None:
        dialogs.append(f"{dialog.type}: {dialog.message}")
        dialog.dismiss()

    context.on("dialog", refuse)
    yield context.new_page()
    context.close()
    assert dialogs == []


@pytest.fixture
def opened(page: Page, running_household) -> Iterator[Page]:
    """The application is open, with the list of accounts. The browser must not complain about anything."""
    noticed: list[str] = []

    def notice(message: ConsoleMessage) -> None:
        # The browser itself writes this line for every refused request.
        if message.type in {"error", "warning"} and not message.text.startswith("Failed to load resource"):
            noticed.append(message.text)

    page.on("console", notice)
    page.on("pageerror", lambda error: noticed.append(str(error)))
    page.set_default_timeout(5_000)
    page.goto(f"{running_household.origin}/#key={running_household.keys.new_one_time_key()}")
    expect(page.get_by_role("heading", name="Dashboard", exact=True)).to_be_visible()
    go_to(page, "Accounts")
    yield page
    assert noticed == []
