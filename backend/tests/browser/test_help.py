"""The user guide inside of the application."""

from playwright.sync_api import Page, expect

from interface import field, go_to, press


def test_the_help_beside_the_work(opened: Page, household) -> None:
    household.open_account("Broker", "Investment accounts", opening_balance="1000.00")
    opened.reload()
    asked_elsewhere: list[str] = []
    opened.on("request", lambda one: asked_elsewhere.append(one.url) if "127.0.0.1" not in one.url else None)

    # On a page, with the keyboard. A link leads on, and "Back" returns.
    go_to(opened, "Reconciliation")
    opened.keyboard.press("Alt+h")
    window = opened.get_by_role("dialog", name="Help: Reconciliation")
    expect(window.get_by_role("heading", name="When a difference remains")).to_be_visible()
    opened.keyboard.press("Escape")
    expect(window).to_have_count(0)

    # In a window, above what is typed there. It is still there afterwards.
    go_to(opened, "Investments")
    press(opened, "New transaction")
    field(opened, "Price").fill("35.12")
    press(opened, "Help: New investment transaction")
    help_window = opened.get_by_role("dialog", name="Help: Investments")
    expect(help_window.get_by_role("heading", name="Calculating one value from the others")).to_be_in_viewport()
    opened.keyboard.press("Escape")
    expect(help_window).to_have_count(0)
    expect(field(opened, "Price")).to_have_value("35.12")

    # The link to the whole guide would lose it, so the application asks.
    press(opened, "Help: New investment transaction")
    help_window.get_by_role("link", name="Open the whole guide").click()
    press(opened, "Discard")
    expect(opened.get_by_role("heading", name="Investments", exact=True)).to_be_visible()
    expect(opened.get_by_role("heading", name="Calculating one value from the others")).to_be_in_viewport()

    # The search, and a result further down in a topic.
    opened.get_by_label("Search the guide").fill("swapped digits")
    opened.get_by_role("list", name="Results").get_by_role("link", name="When a difference remains").click()
    expect(opened.get_by_role("heading", name="When a difference remains")).to_be_in_viewport()
    expect(opened.locator("mark").first).to_be_visible()
    assert asked_elsewhere == []
