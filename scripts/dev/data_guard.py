"""Refuses financial data, secrets and private words before they enter Git.

It looks at the content of the files, so renaming a file does not help. It runs before every commit.

    data_guard.py             what is about to be committed
    data_guard.py --all       every file of the current version
    data_guard.py --history   every file and message of the whole history
"""

import argparse
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

FORBIDDEN_NAMES = re.compile(
    r"\.((db|sqlite3?)(-\w+)?|zip|7z|rar|gz|tgz|dmg|exe|msi|pkg|log|bak|backup|q(if|df.*|db|el|ph|sd|tx|fx)|ofx|csv|tsv|xls[xmb]?|ods|numbers|pdf"
    r"|pem|key|p12|pfx)$|(^|/)\.env($|\.)|(^|/)pfm-|(^|/)server\.json$",
    re.IGNORECASE,
)
SIGNATURES = {
    b"SQLite format 3\0": "an SQLite database",
    b"PK\x03\x04": "a backup, an Excel file or another ZIP archive",
    b"PK\x05\x06": "a ZIP archive",
    b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1": "an old Excel or Quicken file",
    b"\xac\x9e\xbd\x8f": "a Quicken data file",
    b"QW Ver. ": "a Quicken data file",
    b"QEL ": "a Quicken data file",
    b"%PDF-": "a PDF document",
    b"\x1f\x8b": "a compressed file",
    b"7z\xbc\xaf\x27\x1c": "a compressed file",
    b"Rar!": "a compressed file",
    b"OFXHEADER": "a bank statement (OFX)",
}
# The only binary files a project like this needs, and how they must begin.
KNOWN_BINARY = {".png": b"\x89PNG", ".ico": b"\0\0\1\0", ".woff2": b"wOF2"}
SOURCE_CODE = {".css", ".html", ".js", ".json", ".lock", ".md", ".mjs", ".py", ".sql", ".toml", ".ts", ".tsx", ".yml"}
QIF = re.compile(r"^\s*!(Type|Account|Option|Clear)\b", re.IGNORECASE | re.MULTILINE)
OFX = re.compile(r"<OFX>|<\?OFX", re.IGNORECASE)
DATE = r"(?<!\d)(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2})"
AMOUNT = r"\d[.,]\d{2}(?!\d)"
STATEMENT_LINE = re.compile(rf"^(?=.*{DATE})(?=.*{AMOUNT}).*[,;\t].*[,;\t].*$", re.MULTILINE)
SECRETS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{36}|\bgithub_pat_\w{40}|\bAKIA[0-9A-Z]{16}\b"
    r"|\bsk-ant-[\w-]{20}"
)
FIXTURES = "backend/tests/fixtures/"


def git(*arguments: str) -> bytes:
    return subprocess.run(["git", *arguments], check=True, capture_output=True).stdout


def private_words(root: Path) -> list[re.Pattern[str]]:
    file = root / ".private-words"
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    # Found at the beginning or end of a longer name too, but not in the middle of a checksum.
    return [
        re.compile(rf"(?<![^\W_]){word}|{word}(?![^\W_])", re.IGNORECASE)
        for word in (re.escape(line.strip()) for line in lines if line.strip())
    ]


def home_folder(home: Path) -> re.Pattern[str] | None:
    """It often contains a person's name. A short one, such as /root, says nothing about anybody."""
    if len(home.parts) < 3:
        return None
    return re.compile(r"[\\/]+".join(re.escape(part.strip("\\/")) for part in home.parts) + r"(?!\w)", re.IGNORECASE)


HOME = home_folder(Path.home())


def problem_with(path: str, content: bytes, words: list[re.Pattern[str]]) -> str | None:
    """Why this file must not be committed. The reason never repeats the content."""
    text = content.decode("utf-8", errors="replace")
    if HOME and HOME.search(text):
        return "contains the path of the home folder on this computer"
    if any(word.search(path) or word.search(text) for word in words):
        return "contains a word from .private-words"
    if SECRETS.search(text):
        return "contains a key or an access token"
    name = PurePosixPath(path)
    if path.startswith(FIXTURES) and name.name.startswith("fictional_"):
        return None
    if FORBIDDEN_NAMES.search(path):
        return "is a kind of file that may contain financial data or secrets"
    for signature, kind in SIGNATURES.items():
        if content.startswith(signature):
            return f"is {kind}"
    suffix = name.suffix.lower()
    if b"\0" in content or suffix in KNOWN_BINARY:
        begins = KNOWN_BINARY.get(suffix)
        return None if begins and content.startswith(begins) else "is an unknown binary file"
    if suffix in SOURCE_CODE:
        return None
    if QIF.search(text):
        return "is a Quicken export (QIF)"
    if OFX.search(text):
        return "is a bank statement (OFX)"
    if len(STATEMENT_LINE.findall(text)) >= 5:
        return "looks like a bank statement"
    return None


def changed(raw: bytes) -> Iterator[tuple[str, str]]:
    """Checksum and path of every file in the output of git --raw -z."""
    fields = iter(raw.split(b"\0"))
    for field in fields:
        if b":" in field:
            _, _, _, checksum, status = field[field.index(b":") :].split()
            path = next(fields).decode("utf-8", errors="replace")
            if status != b"D":
                yield checksum.decode(), path


def contents(checksums: list[str]) -> Iterator[bytes]:
    process = subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert process.stdin and process.stdout
    with process:
        for checksum in checksums:
            process.stdin.write(f"{checksum}\n".encode())
            process.stdin.flush()
            kind_and_size = process.stdout.readline().split()
            if len(kind_and_size) != 3:  # a link to another repository has no content here
                yield b""
                continue
            yield process.stdout.read(int(kind_and_size[2]))
            process.stdout.read(1)


def main() -> int:
    parser = argparse.ArgumentParser(description="Refuse financial data, secrets and private words")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--all", action="store_true", help="check every file of the current version")
    choice.add_argument("--history", action="store_true", help="check the whole history")
    options = parser.parse_args()

    root = Path(git("rev-parse", "--show-toplevel").decode().strip())
    words = private_words(root)
    problems = []
    if options.history:
        files = list(changed(git("log", "--all", "-m", "--raw", "-z", "--no-abbrev", "--no-renames", "--format=")))
        for message in git("log", "--all", "--format=%h %B%x00").decode("utf-8", errors="replace").split("\0"):
            if any(word.search(message) for word in words):
                problems.append(f"The message of commit {message.split()[0]} contains a word from .private-words")
        people = sorted(set(git("log", "--all", "--format=%an <%ae>%n%cn <%ce>").decode().splitlines()))
        print("Names and addresses stored in the history: " + ", ".join(people))
    elif options.all:
        entries = (entry.split(b"\t", 1) for entry in git("ls-files", "-s", "-z").split(b"\0") if entry)
        files = [(left.split()[1].decode(), path.decode("utf-8", errors="replace")) for left, path in entries]
    else:
        files = list(changed(git("diff", "--cached", "--raw", "-z", "--no-abbrev", "--no-renames")))

    files = sorted(set(files), key=lambda file: file[1])
    for (_, path), content in zip(files, contents([checksum for checksum, _ in files]), strict=True):
        problem = problem_with(path, content, words)
        if problem:
            problems.append(f"{path} {problem}")
    if problems:
        print("Refused, because this must not enter Git:", *sorted(set(problems)), sep="\n  ", file=sys.stderr)
        print("Remove a file from the commit with: git restore --staged FILE", file=sys.stderr)
        return 1
    print(f"Checked {len(files)} files: no financial data, secrets or private words found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
