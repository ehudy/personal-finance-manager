"""Runs all tests and checks side by side.

check.py                     everything
check.py backend frontend    only these parts
check.py --every-line        also kills the program at every single line of the database code
"""

import argparse
import os
import re
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from tools import BACKEND, FRONTEND, ROOT, Application, node_env, npm, run_script

PYTHON = [sys.executable, "-X", "utf8"]
SCRIPTS = "../scripts"
SLOWEST_FIRST = ["install", "browser", "backend", "types", "frontend", "format"]
ONE_BY_ONE = {"test_killed.py"}


@dataclass(frozen=True)
class Check:
    name: str
    command: Sequence[str]
    folder: Path = BACKEND
    env: Mapping[str, str] | None = None


@dataclass(frozen=True)
class Result:
    check: Check
    passed: bool
    seconds: float
    output: str


def tests_in(*folders: str, one_by_one: bool = False) -> list[Check]:
    """A process for each file with tests or, if they take long, for each test."""
    names = []
    for file in sorted(file for folder in folders for file in (BACKEND / "tests" / folder).glob("test_*.py")):
        name = file.relative_to(BACKEND).as_posix()
        tests = re.findall(r"^def (test_\w+)", file.read_text(encoding="utf-8"), re.MULTILINE)
        names += [f"{name}::{test}" for test in tests] if one_by_one or file.name in ONE_BY_ONE else [name]
    return [Check(name, [*PYTHON, "-m", "pytest", "-q", "-p", "no:cacheprovider", name]) for name in names]


def interface(name: str, script: str) -> Check:
    return Check(f"interface: {name}", npm("run", "--silent", script), FRONTEND, node_env())


def parts() -> dict[str, list[Check]]:
    return {
        "format": [
            Check("ruff check", [*PYTHON, "-m", "ruff", "check", ".", SCRIPTS]),
            Check("ruff format", [*PYTHON, "-m", "ruff", "format", "--check", ".", SCRIPTS]),
            interface("lint", "lint"),
        ],
        "types": [
            *(
                Check(
                    f"mypy for {system}",
                    [*PYTHON, "-m", "mypy", "--platform", system, "--cache-dir", f".mypy_cache/{system}"],
                )
                for system in ("darwin", "win32", "linux")
            ),
            interface("types", "types"),
            Check("API types", [*PYTHON, f"{SCRIPTS}/dev/api_types.py", "--check"]),
            Check("third-party notices", [*PYTHON, f"{SCRIPTS}/dev/notices.py", "--check"]),
        ],
        "backend": tests_in("unit", "integration", "security", "repo"),
        "install": tests_in("install", one_by_one=True),
        "frontend": [interface("tests", "test")],
        "browser": tests_in("browser"),
    }


def execute(check: Check) -> Result:
    started = time.monotonic()
    done = subprocess.run(
        check.command, cwd=check.folder, env=check.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
    )  # fmt: skip
    return Result(check, done.returncode == 0, time.monotonic() - started, done.stdout.strip())


def show(result: Result) -> None:
    lines = result.output.splitlines() or [""]
    summary = lines[-1] if result.passed and "pytest" in result.check.command else ""
    print(
        f"{'ok    ' if result.passed else 'FAILED'} {result.check.name} ({result.seconds:.1f} s) {summary}", flush=True
    )
    if not result.passed:
        print("\n".join(f"    {line}" for line in lines[-80:]), flush=True)


def main() -> int:
    everything = parts()
    parser = argparse.ArgumentParser(description="Run all tests and checks side by side")
    parser.add_argument("parts", nargs="*", metavar="part", help=", ".join(everything))
    parser.add_argument("--every-line", action="store_true", help="before a release, takes a few minutes more")
    options = parser.parse_args()
    if options.every_line:
        os.environ["PFM_TEST_EVERY_LINE"] = "1"
    chosen = options.parts or list(everything)
    unknown = sorted(set(chosen) - set(everything))
    if unknown:
        parser.error(f"there is no part named {unknown[0]}")

    started = time.monotonic()
    application = Application(ROOT)
    if not application.is_installed():
        application.install_packages(development=True)
    # Several tests need the finished interface, so it is built before the others begin.
    results = [execute(interface("build", "build"))]
    show(results[0])
    if results[0].passed:
        # The slowest parts begin first.
        checks = [check for name in sorted(chosen, key=SLOWEST_FIRST.index) for check in everything[name]]
        with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:
            for future in as_completed([pool.submit(execute, check) for check in checks]):
                results.append(future.result())
                show(results[-1])
    failed = [result.check.name for result in results if not result.passed]
    seconds = time.monotonic() - started
    print(f"\n{len(results) - len(failed)} of {len(results)} passed in {seconds:.0f} s", *failed, sep="\n  FAILED ")
    return int(bool(failed))


if __name__ == "__main__":
    run_script(main)
