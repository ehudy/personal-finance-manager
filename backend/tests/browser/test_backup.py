"""What a user does with backups: back up to a drive, add an entry, restore, see it gone."""

import re
from pathlib import Path

from playwright.sync_api import Page, expect

from interface import choose, go_to, in_sidebar, no_dialog, open_register, press, type_fields


def test_an_entry_after_the_backup_is_gone_after_restoring(opened: Page, household, tmp_path: Path) -> None:
    bank = household.open_account("Bank A", opening_balance="1000.00")
    household.pay(bank, household.add_category("Food"), "50.00")
    drive = tmp_path / "USB כונן"
    drive.mkdir()
    opened.reload()

    go_to(opened, "Backup / Restore")
    expect(opened.get_by_text("There is no backup yet. 2 new entries.")).to_be_visible()
    press(opened, "Change ...")
    dialog = opened.get_by_role("dialog", name="Choose the backup folder")
    dialog.get_by_label("Folder", exact=True).fill(str(drive.parent))
    opened.keyboard.press("Enter")
    dialog.get_by_role("button", name=drive.name, exact=True).click()
    expect(dialog.get_by_label("Folder", exact=True)).to_have_value(str(drive.resolve()))
    press(opened, "New folder")
    opened.keyboard.type("Backups")
    opened.keyboard.press("Enter")
    expect(dialog.get_by_label("Folder", exact=True)).to_have_value(str(drive.resolve() / "Backups"))
    press(opened, "Use this folder")
    no_dialog(opened)

    press(opened, "Back up now")
    expect(opened.get_by_text("The backup is complete and was checked")).to_be_visible()
    expect(opened.get_by_text("Nothing new since then.")).to_be_visible()
    press(opened, "Portable backup")
    expect(opened.get_by_role("row", name=re.compile("Portable PFM-"))).to_be_visible()
    full, portable = sorted((drive / "Backups").iterdir())
    assert (full.name[-9:], portable.name[-13:]) == ("-full.zip", "-portable.zip")

    close_notices(opened)
    with opened.expect_download() as download:  # the same file, byte by byte
        choose(opened, full.name, "Download")
    assert download.value.suggested_filename == full.name
    assert Path(download.value.path()).read_bytes() == full.read_bytes()

    for file in (full, portable):
        open_register(opened, "Bank A")
        opened.keyboard.press("ControlOrMeta+a")
        type_fields(opened, "05/02/2026", "", "After the backup", "Food", "", "7.00")
        opened.keyboard.press("Enter")
        expect(in_sidebar(opened, "Bank A")).to_contain_text("₪943.00")

        go_to(opened, "Backup / Restore")
        close_notices(opened)
        choose(opened, file.name, "Restore ...")
        dialog = opened.get_by_role("dialog", name="Replace your data by this backup?")
        expect(dialog.get_by_role("row", name="Entries 2 3")).to_be_visible()
        expect(dialog.get_by_role("row", name="Net worth ₪950.00 ₪943.00")).to_be_visible()
        expect(dialog.get_by_text("1 new entry that is in no backup yet")).to_be_visible()
        household.database.close()  # a database that another program has open is not replaced
        press(opened, "Replace my data")
        expect(opened.get_by_text("The backup was restored.")).to_be_visible()
        no_dialog(opened)
        expect(in_sidebar(opened, "Bank A")).to_contain_text("₪950.00")
        expect(opened.get_by_text("Nothing new since then.")).to_be_visible()
        open_register(opened, "Bank A")
        expect(opened.get_by_text("After the backup")).to_have_count(0)


def close_notices(page: Page) -> None:
    """They disappear by themselves after a few seconds. Until then, they can cover the end of a page."""
    notices = page.get_by_role("status").filter(has=page.get_by_role("button", name="Close"))
    while notices.count():
        notices.get_by_role("button", name="Close").first.click()


def test_the_reminder_is_above_every_page(opened: Page, household) -> None:
    bank, food = household.open_account("Bank A"), household.add_category("Food")
    for _ in range(9):
        household.pay(bank, food, "1.00")
    opened.reload()
    reminder = opened.get_by_text("10 new entries, and no backup yet.")
    expect(reminder).to_be_visible()
    go_to(opened, "Payees")
    press(opened, "Remind me later")
    expect(reminder).to_have_count(0)
    expect(opened.get_by_role("link", name="Backup / Restore 10 not backed up")).to_be_visible()
    for _ in range(10):
        household.pay(bank, food, "1.00")
    opened.reload()
    expect(opened.get_by_text("20 new entries, and no backup yet.")).to_be_visible()
    press(opened, "Back up now")
    expect(opened.get_by_text("The backup is complete and was checked")).to_be_visible()
    expect(opened.get_by_text("20 new entries")).to_have_count(0)
    expect(opened.get_by_role("link", name="Backup / Restore", exact=True)).to_be_visible()


def test_a_refused_file_is_explained(opened: Page, household, tmp_path: Path) -> None:
    household.open_account("Bank A")
    (tmp_path / "photos.zip").write_bytes(b"not a backup")
    opened.reload()
    go_to(opened, "Backup / Restore")
    press(opened, "Choose another file ...")
    dialog = opened.get_by_role("dialog", name="Choose a backup")
    dialog.get_by_label("Folder", exact=True).fill(str(tmp_path))
    opened.keyboard.press("Enter")
    dialog.get_by_role("button", name=re.compile("^photos.zip")).click()
    expect(dialog.get_by_role("alert")).to_contain_text("This backup is damaged or incomplete.")
    opened.keyboard.press("Escape")
    no_dialog(opened)
    expect(in_sidebar(opened, "Bank A")).to_be_visible()
