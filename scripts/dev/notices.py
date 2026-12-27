"""Writes THIRD_PARTY_NOTICES.md: everything that is part of the packages, with its license.

notices.py            write the file
notices.py --check    fail if it is not up to date

The lists come from the lock files, and the texts from the installed packages, so nobody has to remember anything.
"""

import argparse
import json
import re
import tomllib
from dataclasses import dataclass
from importlib.metadata import Distribution, distribution
from pathlib import Path

from tools import BACKEND, FRONTEND, ROOT, Problem, run_script

OWN = "personal-finance-manager"
FILE = ROOT / "THIRD_PARTY_NOTICES.md"
PYTHON_COMPONENTS = Path(__file__).parent / "notices" / "python_components.txt"
IS_LICENSE = re.compile(r"(licen[cs]e|copying|notice)", re.IGNORECASE)

HEAD = """# Third-party notices

Personal Finance Manager contains the work of other people. This file names every part, its license, and the text of that license. It is written by `scripts/dev/notices.py` from the lock files, so please do not change it by hand.

None of these projects is connected with this one, or recommends it.

"""  # noqa: E501
PYTHON = """## Python

The standalone packages contain Python 3.14 from [python-build-standalone](https://github.com/astral-sh/python-build-standalone). Its own license is the file `LICENSE.txt` in the folder of Python. It is built with these parts:

| Part | License |
|---|---|
| [Python](https://www.python.org) | PSF-2.0 |
| [OpenSSL](https://www.openssl.org) | Apache-2.0 |
| [SQLite](https://sqlite.org/copyright.html) | Public domain |
| [Expat](https://libexpat.github.io) | MIT |
| [libffi](https://sourceware.org/libffi/) | MIT |
| [libmpdec](https://www.bytereef.org/mpdecimal/) | BSD-2-Clause |
| [mimalloc](https://github.com/microsoft/mimalloc) | MIT |
| [zlib](https://zlib.net) | Zlib |
| [bzip2](https://sourceware.org/bzip2/) | bzip2-1.0.6 |
| [XZ Utils, liblzma](https://tukaani.org/xz/) | 0BSD |
| [Zstandard](https://facebook.github.io/zstd/) | BSD-3-Clause |
| Microsoft Visual C++ runtime, only for Windows | Microsoft's terms for redistributable code, as in Python's `LICENSE.txt` |

"""  # noqa: E501


@dataclass(frozen=True)
class Part:
    name: str
    version: str
    license: str
    texts: tuple[str, ...]


def _clean(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\t", "    ").split("\n")).strip()


def _stated(package: Distribution) -> str:
    data = package.metadata
    classifiers = [text.rpartition(" :: ")[2] for text in data.get_all("Classifier", []) if "License" in text]
    return data.get("License-Expression") or data.get("License") or " ".join(classifiers)


def python_packages() -> list[Part]:
    """Those that a user receives, on any system."""
    lock = {
        entry["name"]: entry for entry in tomllib.loads((BACKEND / "uv.lock").read_text(encoding="utf-8"))["package"]
    }
    needed, waiting = set[str](), [OWN]
    while waiting:
        name = waiting.pop()
        if name not in needed:
            needed.add(name)
            waiting += [item["name"] for item in lock[name].get("dependencies", [])]
    parts = []
    for name in sorted(needed - {OWN}):
        package = distribution(name)
        files = [file for file in package.files or [] if IS_LICENSE.search(file.name) and ".dist-info" in str(file)]
        texts = [_clean(file.read_text(encoding="utf-8")) for file in sorted(files)]
        parts.append(Part(name, package.version, _stated(package), tuple(texts)))
    return parts


def interface_packages() -> list[Part]:
    packages = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    parts = {}
    for path, entry in packages.items():
        if path and not entry.get("dev"):
            name = path.rpartition("node_modules/")[2]
            files = [file for file in sorted((FRONTEND / path).glob("*")) if IS_LICENSE.match(file.name)]
            texts = tuple(_clean(file.read_text(encoding="utf-8")) for file in files if file.is_file())
            parts[name, entry["version"]] = Part(name, entry["version"], entry["license"], texts)
    return [parts[key] for key in sorted(parts)]


def _table(parts: list[Part]) -> str:
    rows = "".join(f"| {part.name} | {part.version} | {part.license} |\n" for part in parts)
    return f"| Package | Version | License |\n|---|---|---|\n{rows}\n"


def notices() -> str:
    python, interface = python_packages(), interface_packages()
    if missing := [part.name for part in [*python, *interface] if not any(part.texts)]:
        raise Problem("license_text_missing", f"There is no license text for {', '.join(missing)}.")
    used: dict[str, list[str]] = {}
    for part in [*python, *interface]:
        for text in part.texts:
            used.setdefault(text, []).append(part.name)
    texts = "".join(
        f"### {', '.join(dict.fromkeys(names))}\n\n~~~text\n{text}\n~~~\n\n" for text, names in used.items() if text
    )
    components = _clean(PYTHON_COMPONENTS.read_text(encoding="utf-8"))
    return (
        f"{HEAD}{PYTHON}"
        f"## Python packages\n\n{_table(python)}"
        f"## Packages inside of the interface\n\n{_table(interface)}"
        f"## License texts of the packages\n\n{texts}"
        "## License texts of the parts of Python\n\nAs in the documentation of Python 3.14.\n\n"
        f"~~~text\n{components}\n~~~\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the list of everything that others have made")
    parser.add_argument("--check", action="store_true", help="only compare")
    text = notices()
    if parser.parse_args().check:
        if not FILE.exists() or FILE.read_text(encoding="utf-8") != text:
            raise Problem("notices_old", f"{FILE.name} is not up to date.", "Run scripts/dev/notices.py")
        return 0
    FILE.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {FILE.name}.")
    return 0


if __name__ == "__main__":
    run_script(main)
