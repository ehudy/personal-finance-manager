"""Makes a release. Nothing here publishes anything: the results stay on this computer.

release.py version 0.2.0    write the version number into every file that needs it
release.py archive          write the archives and their checksums into dist/
release.py branch           add the version to the local branch "release"
"""

import argparse
import gzip
import hashlib
import io
import os
import re
import subprocess
import tarfile
import tempfile
import time
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from tools import FRONTEND, ROOT, Problem, node_env, npm, run, run_script

NAME = "personal-finance-manager"
WEB = "backend/src/pfm/web"
BRANCH = "refs/heads/release"
VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
VERSION_PLACES = [
    ("backend/src/pfm/version.py", r'^VERSION = "([^"]+)"'),
    ("backend/pyproject.toml", r'^version = "([^"]+)"'),
    ("backend/uv.lock", rf'^name = "{NAME}"\nversion = "([^"]+)"'),
    ("frontend/package.json", r'^  "version": "([^"]+)"'),
    ("frontend/package-lock.json", r'\A\{\n  "name": "[^"]+",\n  "version": "([^"]+)"'),
    ("frontend/package-lock.json", r'^    "": \{\n      "name": "[^"]+",\n      "version": "([^"]+)"'),
]


@dataclass(frozen=True)
class ReleasedFile:
    content: bytes
    executable: bool


def git(*arguments: str, env: Mapping[str, str] | None = None, content: bytes | None = None) -> bytes:
    command = ["git", *arguments]
    return subprocess.run(
        command, cwd=ROOT, env={**os.environ, **(env or {})}, input=content, check=True, capture_output=True
    ).stdout


def git_text(*arguments: str) -> str:
    return git(*arguments).decode().strip()


def set_version(version: str) -> None:
    if not VERSION.fullmatch(version):
        raise Problem("version_invalid", f"{version} is not a version number.", "It needs three numbers, as in 0.2.0.")
    for name, pattern in VERSION_PLACES:
        text = (ROOT / name).read_text(encoding="utf-8")
        match = re.search(pattern, text, re.MULTILINE)
        if match is None:
            raise Problem("version_place_missing", f"The version number was not found in {name}.")
        (ROOT / name).write_text(
            text[: match.start(1)] + version + text[match.end(1) :], encoding="utf-8", newline="\n"
        )
    print(f"The version is now {version}. Write its section in CHANGELOG.md.")


def checked_version() -> str:
    """The version to release. Refuses anything that would make the release unclear."""
    if git_text("status", "--porcelain"):
        raise Problem("not_committed", "There are changes that are not committed.", "Commit them first.")
    versions = set()
    for name, pattern in VERSION_PLACES:
        match = re.search(pattern, (ROOT / name).read_text(encoding="utf-8"), re.MULTILINE)
        versions.add(match[1] if match else f"missing in {name}")
    if len(versions) != 1:
        raise Problem("versions_differ", f"The version numbers differ: {', '.join(sorted(versions))}.")
    version = versions.pop()
    if not re.search(rf"^## {re.escape(version)}\b", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE):
        raise Problem("changelog_missing", f"CHANGELOG.md has no section for version {version}.")
    return version


def changes_of(version: str) -> str:
    """The section of this version in the changelog."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(rf"^## {re.escape(version)}\b[^\n]*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return match[1].strip() if match else ""


def write_checksums(files: Sequence[Path], place: Path) -> None:
    """In the form that `shasum --check` understands."""
    lines = [f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n" for file in files]
    place.write_text("".join(lines), encoding="utf-8", newline="\n")


def build_interface() -> None:
    print("Building the interface ...", flush=True)
    run(npm("ci", "--no-audit"), folder=FRONTEND, env=node_env(), what="Installing the interface packages")
    run(npm("run", "build"), folder=FRONTEND, env=node_env(), what="Building the interface")


def interface_files() -> dict[str, ReleasedFile]:
    folder = ROOT / WEB
    files = {f"{WEB}/{file.relative_to(folder).as_posix()}": file for file in folder.rglob("*") if file.is_file()}
    if f"{WEB}/index.html" not in files:
        raise Problem("interface_missing", "The interface is not built.")
    return {name: ReleasedFile(files[name].read_bytes(), executable=False) for name in sorted(files)}


def source_files() -> dict[str, ReleasedFile]:
    """The committed files, with the line endings that each system needs."""
    files = {}
    with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", "HEAD"))) as archive:
        for entry in archive:
            content = archive.extractfile(entry) if entry.isfile() else None
            if content:
                files[entry.name] = ReleasedFile(content.read(), bool(entry.mode & 0o100))
    return files


def make_archives(version: str) -> list[Path]:
    """Two archives with the same files. The same commit always gives exactly the same archives."""
    files = dict(sorted((source_files() | interface_files()).items()))
    moment = int(git_text("log", "-1", "--format=%ct"))
    top = f"{NAME}-{version}"
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)

    zip_file = dist / f"{top}.zip"
    with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, file in files.items():
            info = zipfile.ZipInfo(f"{top}/{name}", time.gmtime(moment)[:6])
            info.create_system = 3  # Unix, so that macOS keeps the permission to run
            info.external_attr = (0o100755 if file.executable else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, file.content)

    tar_file = dist / f"{top}.tar.gz"
    with (
        tar_file.open("wb") as raw,
        gzip.GzipFile("", "wb", fileobj=raw, mtime=moment) as packed,
        tarfile.open(fileobj=packed, mode="w", format=tarfile.PAX_FORMAT) as archive,
    ):
        for name, file in files.items():
            entry = tarfile.TarInfo(f"{top}/{name}")
            entry.size, entry.mtime, entry.mode = len(file.content), moment, 0o755 if file.executable else 0o644
            archive.addfile(entry, io.BytesIO(file.content))

    made = [zip_file, tar_file]
    write_checksums(made, dist / f"{top}.sha256")
    return made


def add_to_branch(version: str) -> str:
    """Add one commit to the branch "release" without touching the files or the branch you are working on."""
    parent = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", BRANCH], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    if parent and f'VERSION = "{version}"' in git_text("show", f"{parent}:backend/src/pfm/version.py"):
        raise Problem("already_released", f"Version {version} is already on the release branch.")
    with tempfile.TemporaryDirectory() as folder:
        index = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        git("read-tree", "HEAD", env=index)
        for name, file in interface_files().items():
            checksum = git("hash-object", "-w", "--stdin", content=file.content).decode().strip()
            git("update-index", "--add", "--cacheinfo", f"100644,{checksum},{name}", env=index)
        tree = git("write-tree", env=index).decode().strip()
    commit = git_text("commit-tree", tree, *(["-p", parent] if parent else []), "-m", f"Release {version}")
    git("update-ref", BRANCH, commit, parent or "0" * 40)
    return commit


def main() -> int:
    parser = argparse.ArgumentParser(description="Make a release. Nothing is published.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("version", help="write the version number everywhere").add_argument("number")
    for name, text in (("archive", "write archives into dist/"), ("branch", "add the version to the branch release")):
        command = commands.add_parser(name, help=text)
        command.add_argument("--keep-interface", action="store_true", help="use the interface that is already built")
    options = parser.parse_args()
    if options.command == "version":
        set_version(options.number)
        return 0
    version = checked_version()
    if not options.keep_interface:
        build_interface()
    if options.command == "archive":
        print("\n".join(str(file) for file in make_archives(version)))
    else:
        print(f"Version {version} is on the local branch release: {add_to_branch(version)[:10]}")
    return 0


if __name__ == "__main__":
    run_script(main)
