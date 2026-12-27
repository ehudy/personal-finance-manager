"""Short ways to use the interface in a browser, as a user does: by what is written on it."""

import re

from playwright.sync_api import Locator, Page, expect


def go_to(page: Page, area: str) -> None:
    # The first one, because "Recurring transactions" below also contains "Transactions".
    page.get_by_role("navigation", name="Areas").get_by_role("link", name=area).first.click()
    expect(page.get_by_role("heading", name=area, exact=True)).to_be_visible()


def press(page: Page, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()


def choose(page: Page, thing: str, action: str) -> None:
    press(page, f"Actions for {thing}")
    page.get_by_role("menuitem", name=action, exact=True).click()


def field(page: Page, label: str) -> Locator:
    return page.get_by_role("dialog").get_by_label(label, exact=True)


def fill(page: Page, **fields: str) -> None:
    for label, text in fields.items():
        field(page, label.replace("_", " ")).fill(text)


def row(page: Page, name: str) -> Locator:
    return page.get_by_role("row").filter(has=page.get_by_text(name, exact=True))


def in_sidebar(page: Page, account: str) -> Locator:
    return page.get_by_role("navigation", name="Accounts with balances").get_by_role("link", name=account).first


def next_entry(page: Page, column: str = "Date") -> Locator:
    """A field in the last row of a register, where the next entry is typed."""
    return page.get_by_role("row", name="New entry").get_by_label(column, exact=True)


def open_register(page: Page, account: str) -> None:
    in_sidebar(page, account).click()
    expect(page.get_by_role("heading", name=account, exact=True)).to_be_visible()
    expect(next_entry(page)).to_be_focused()
    expect(page.get_by_text(re.compile(r"^[\d,]+ entr(y|ies)"))).to_be_visible()  # the others are loaded a moment later
    page.wait_for_function("""() => {
        const grid = document.querySelector("[role=grid]"), last = Number(grid?.getAttribute("aria-rowcount")) - 1;
        return last === 1 || grid.querySelector(`[role=row][aria-selected][aria-rowindex="${last}"]`) !== null;
    }""")  # and drawn after that: the first row has the headings, and the last one the next entry


def type_fields(page: Page, *texts: str) -> None:
    """Type into one field after the other, as fast as the browser accepts it. "" leaves a field as it is."""
    for place, text in enumerate(texts):
        if place:
            page.keyboard.press("Tab")
        page.keyboard.type(text)


def table(page: Page) -> list[dict[str, str]]:
    """What the drawn rows of the table show, by the headings of the columns. The next entry is not among them."""
    return page.evaluate("""() => {
        const place = (row) => Number(row.getAttribute("aria-rowindex"));
        const texts = (row, role) => [...row.querySelectorAll(`[role=${role}]`)].map((cell) => cell.textContent);
        const names = texts(document.querySelector("[role=grid]"), "columnheader");
        const rows = [...document.querySelectorAll("[role=grid] [role=row][aria-selected]")];
        return rows.sort((one, other) => place(one) - place(other))
          .map((row) => Object.fromEntries(texts(row, "gridcell").map((text, index) => [names[index], text])));
    }""")


def no_dialog(page: Page) -> None:
    expect(page.get_by_role("dialog")).to_have_count(0)


def click_after(amount: Locator, letters: int) -> None:
    """A click between two digits. The amount stands at the right end of its field."""
    left = amount.evaluate(
        """(field, letters) => {
            const style = getComputedStyle(field), text = document.createElement("span");
            text.style.cssText = `position: fixed; white-space: pre; font: ${style.fontSize} ${style.fontFamily};`;
            text.style.fontVariantNumeric = style.fontVariantNumeric;
            text.textContent = field.value.slice(letters);
            document.body.append(text);
            const { width } = text.getBoundingClientRect();
            text.remove();
            return field.offsetWidth - parseFloat(style.paddingRight) - width;
        }""",
        letters,
    )
    amount.click(position={"x": left, "y": 10})
