"""The guard must refuse financial data, also when a file is renamed, and must let ordinary files pass."""

import io
import os
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
GUARD = [sys.executable, "-I", str(ROOT / "scripts" / "dev" / "data_guard.py")]
STATEMENT = "Date,Payee,Amount\n" + "".join(
    f"{day:02}/01/2026,Fictional shop {day},-{day}4.50\n" for day in range(1, 9)
)


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    folder = tmp_path / "project with דוגמה"
    folder.mkdir()
    git(folder, "init", "--quiet", "--initial-branch=main")
    git(folder, "config", "user.name", "Example")
    git(folder, "config", "user.email", "example@example.com")
    (folder / ".private-words").write_text("zorblatt\n\nפלוני\n", encoding="utf-8")
    return folder


def git(folder: Path, *arguments: str) -> str:
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    return subprocess.run(
        ["git", *arguments], cwd=folder, env=env, check=True, capture_output=True, encoding="utf-8"
    ).stdout


def guard(folder: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([*GUARD, *arguments], cwd=folder, capture_output=True, encoding="utf-8")


def database(folder: Path) -> bytes:
    path = folder / "temporary"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE t (x)")
    return path.read_bytes()


def archive() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as file:
        file.writestr("data.json", "{}")
    return buffer.getvalue()


def forbidden(tmp_path: Path) -> dict[str, bytes]:
    return {
        "database": database(tmp_path),
        "backup or Excel file": archive(),
        "old Excel file": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100,
        "Quicken data": b"\xac\x9e\xbd\x8f\0\0" + b"\0" * 100,
        "Quicken export": b"!Type:Bank\nD1/ 5'26\nT-12.50\nPFictional shop\n^\n",
        "Quicken export with accounts first": b"\xef\xbb\xbf!Option:AutoSwitch\r\n!Account\r\nNExample\r\n^\r\n",
        "bank statement": STATEMENT.encode(),
        "bank statement in another encoding": STATEMENT.encode("utf-16"),
        "bank statement for Quicken": b"OFXHEADER:100\nDATA:OFXSGML\n<OFX>\n",
        "document": b"%PDF-1.7\n",
        "unknown binary": b"abc\0def" * 10,
        # In two parts, because the guard would otherwise refuse this file.
        "private key": b"-----BEGIN " + b"PRIVATE KEY-----\nabc\n",
        "private word": b"Belongs to Zorblatt's household",
        "private word in another alphabet": "חשבון של פלוני".encode(),
        "private word in a name": b"const zorblattAccount = 1",
    }


def add(repository: Path, files: dict[str, bytes]) -> None:
    for name, content in files.items():
        (repository / name).parent.mkdir(parents=True, exist_ok=True)
        (repository / name).write_bytes(content)
    git(repository, "add", "--force", *files)


@pytest.mark.parametrize("ending", [".txt", "", ".png"])
def test_renamed_files_are_refused(repository: Path, tmp_path: Path, ending: str) -> None:
    kinds = forbidden(tmp_path)
    files = {f"docs/file{number}{ending}": content for number, content in enumerate(kinds.values())}
    add(repository, files)
    result = guard(repository)
    assert result.returncode == 1
    refused = {line.split()[0] for line in result.stderr.splitlines() if line.startswith("  docs/")}
    missed = [kind for kind, name in zip(kinds, files, strict=True) if name not in refused]
    assert missed == []
    assert "zorblatt" not in result.stderr.casefold()


def test_forbidden_names_are_refused(repository: Path) -> None:
    names = ["a.db", "B.SQLITE3", "c.QIF", "d.qdf", "d.QDF-1", "e.csv", "f.XLSX", "PFM-2026", ".env", "g.zip", "h.pem"]
    names += ["i.dmg", "j.exe", "k.sqlite3-wal", "l.log", "data/server.json"]
    add(repository, dict.fromkeys(names, b"harmless"))
    result = guard(repository)
    assert [name for name in names if f"  {name} is a kind of file" not in result.stderr] == []


def test_the_path_of_the_home_folder_is_refused(repository: Path) -> None:
    home = str(Path.home())
    files = {"a.md": f"See {home}/project", "b.py": f'"{home}/x"'.replace("\\", "\\\\"), "c.json": f'"{home}"'}
    add(repository, {name: text.encode() for name, text in files.items()} | {"d.md": b"/Users/example/project"})
    result = guard(repository)
    assert result.stderr.count("contains the path of the home folder on this computer") == 3
    assert home not in result.stderr


def test_what_a_user_or_a_build_leaves_behind_is_ignored() -> None:
    """Git does not even offer these files."""
    names = [
        "pfm.sqlite3", "pfm.sqlite3-wal", "pfm.sqlite3.new", "PFM-2026-12-22-1530-full.zip", "bank.csv", "OLD.QDF",
        "export.QIF", "config.toml", "server.json", "start-abc.json", "instance.lock", "app.log", "x.dmg", "x.exe",
        "x.tar.gz", "SHA256SUMS.txt", "dist/x", "frontend/node_modules/x", "backend/.venv/x", ".tools/x", ".env",
        "x.pem", "x.p12", ".private-words", ".claude/settings.json", "x.tmp",
    ]  # fmt: skip
    result = subprocess.run(["git", "check-ignore", "--no-index", *names], cwd=ROOT, capture_output=True, text=True)
    assert set(names) - set(result.stdout.splitlines()) == set()


def test_ordinary_files_pass(repository: Path, tmp_path: Path) -> None:
    fixtures = repository / "backend" / "tests" / "fixtures"
    fixtures.mkdir(parents=True)
    files = {
        "code.py": 'ROWS = ["2026-01-05,Shop,12.50"]\n' + "".join(f'"2026-01-0{n},a,1.50",\n' for n in range(1, 9)),
        "guide.md": "A QIF file begins like this:\n\n    !Type:Bank\n",
        "lock.json": '"sha512-abczorblattdef=="',
        "readme.txt": "Released on 2026-01-05, 1.50 times faster, really.\n" * 3,
        "backend/tests/fixtures/fictional_statement.csv": STATEMENT,
    }
    for name, text in files.items():
        (repository / name).write_text(text, encoding="utf-8")
    (repository / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0")
    git(repository, "add", "--force", "icon.png", *files)
    result = guard(repository)
    assert (result.returncode, result.stderr) == (0, "")
    assert "Checked 6 files" in result.stdout


def test_fictional_files_belong_only_in_their_folder(repository: Path) -> None:
    (repository / "fictional_statement.csv").write_text(STATEMENT, encoding="utf-8")
    git(repository, "add", "--force", "fictional_statement.csv")
    assert guard(repository).returncode == 1


def test_the_history_is_searched_too(repository: Path) -> None:
    (repository / "notes.txt").write_text(STATEMENT, encoding="utf-8")
    git(repository, "add", "notes.txt")
    git(repository, "commit", "--quiet", "-m", "First")
    git(repository, "rm", "--quiet", "notes.txt")
    git(repository, "commit", "--quiet", "-m", "Removed for Zorblatt")
    assert guard(repository).returncode == 0
    assert guard(repository, "--all").returncode == 0
    result = guard(repository, "--history")
    assert result.returncode == 1
    assert "notes.txt looks like a bank statement" in result.stderr
    assert "The message of commit" in result.stderr
    assert "example@example.com" in result.stdout


def test_the_commit_itself_is_stopped(repository: Path) -> None:
    """The hook really runs, and Git really stops."""
    hook = repository / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    command = " ".join(f"'{Path(part).as_posix()}'" for part in GUARD)
    hook.write_text(f"#!/bin/sh\nexec {command}\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    (repository / "notes.txt").write_text(STATEMENT, encoding="utf-8")
    git(repository, "add", "notes.txt")
    with pytest.raises(subprocess.CalledProcessError) as error:
        git(repository, "commit", "-m", "Try")
    assert "looks like a bank statement" in error.value.stderr


def test_this_project_is_clean() -> None:
    result = guard(ROOT, "--all")
    assert result.returncode == 0, result.stderr
