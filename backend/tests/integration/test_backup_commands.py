"""Backup and restore from a terminal, also when the application does not open any more."""

from contextlib import closing
from pathlib import Path

from household import Household
from pfm.db.connection import Database, connect_file
from pfm.db.migrate import prepare_database


def accounts_in(database: Path) -> list[str]:
    with closing(connect_file(database)) as connection:
        return [row[0] for row in connection.execute("SELECT name FROM accounts ORDER BY id")]


def open_account(launcher, name: str) -> None:
    with closing(Database(launcher.settings.database)) as database:
        Household(database).open_account(name)


def test_backup_and_restore_while_the_application_runs(launcher) -> None:
    prepare_database(launcher.settings)
    open_account(launcher, "Bank A")
    launcher.start()
    said = launcher.ok("backup")
    assert "The backup is complete and was checked" in said
    assert "not encrypted" in said
    launcher.ok("backup", "--kind", "portable")
    files = sorted(launcher.settings.default_backup_folder.iterdir())
    assert [file.name.rsplit("-", 1)[1] for file in files] == ["full.zip", "portable.zip"]
    open_account(launcher, "Bank B")

    refused = launcher.run("restore", "--no-browser", str(files[0]))
    assert refused.returncode == 1  # nobody is there to agree
    assert "Restoring needs your agreement" in refused.stderr
    assert "Net worth" in refused.stdout
    assert "Running and healthy" in launcher.ok("status")  # as before
    assert accounts_in(launcher.settings.database) == ["Bank A", "Bank B"]

    said = launcher.ok("restore", "--no-browser", "--yes", str(files[1]))
    assert "The backup was restored." in said
    assert "Running and healthy" in launcher.ok("status")
    assert accounts_in(launcher.settings.database) == ["Bank A"]


def test_a_backup_replaces_a_damaged_database(launcher) -> None:
    settings = launcher.settings
    prepare_database(settings)
    open_account(launcher, "Bank A")
    assert launcher.run("restore", "--yes").returncode == 1  # there are no backups yet
    launcher.ok("backup")
    backup = next(settings.default_backup_folder.iterdir())
    damaged = b"damaged" * 5000
    settings.database.write_bytes(damaged)
    assert "The database is damaged" in launcher.run("start", "--no-browser").stderr
    assert launcher.run("backup").returncode == 1

    broken = backup.with_name("broken.zip")
    broken.write_bytes(backup.read_bytes()[:3000])
    assert "damaged or incomplete" in launcher.run("restore", "--yes", str(broken)).stderr
    assert settings.database.read_bytes() == damaged  # it came back, because nothing took its place
    assert not list(settings.safety.glob("damaged-*"))

    assert "The damaged database was kept" in launcher.ok("restore", "--no-browser", "--yes", str(backup))
    assert accounts_in(settings.database) == ["Bank A"]
    kept = next(settings.safety.glob("damaged-*"))
    assert (kept / "pfm.sqlite3").read_bytes() == damaged
    assert "Running and healthy" in launcher.ok("status")
