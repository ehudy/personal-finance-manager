"""Rules of the project that a person could forget. See CLAUDE.md."""

import ast
import importlib
import json
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from importlib.metadata import distribution
from pathlib import Path

import pytest

from pfm.version import VERSION

ROOT = Path(__file__).parents[3]
COMMANDS = {"setup", "start", "stop", "status", "update", "backup", "restore", "demo"}
SOURCE = ROOT / "backend" / "src" / "pfm"
DOCUMENTS = sorted([*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")])
SENDS_DATA = re.compile(
    r"sentry|posthog|mixpanel|amplitude|segment|datadog|newrelic|bugsnag|rollbar|google-analytics|plausible"
    r"|opentelemetry-(sdk|exporter|instrumentation)|applicationinsights|logrocket|hotjar"
)
OPEN_LICENSES = re.compile(
    r"^(MIT|MIT-0|ISC|0BSD|BSD.*|Apache.*|PSF.*|Python-2.0|Unlicense|CC0-1.0|BlueOak-1.0.0|MPL-2.0)$"
)


def tracked_files() -> list[Path]:
    output = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout.decode()
    return [ROOT / name for name in output.split("\0") if name and (ROOT / name).is_file()]


def imports(file: Path) -> Iterator[str]:
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (name.name for name in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{file} uses a relative import"
            yield node.module or ""


def test_only_one_package_knows_the_operating_system() -> None:
    asks = re.compile(r"\bsys\.platform\b|\bos\.name\b|\bplatform\.\w+\(|\bimport (fcntl|msvcrt|winreg|ctypes|pwd)\b")
    found = [
        str(file.relative_to(SOURCE))
        for file in SOURCE.rglob("*.py")
        if asks.search(file.read_text(encoding="utf-8")) and not file.is_relative_to(SOURCE / "system")
    ]
    assert found == []


def test_the_launcher_needs_no_packages() -> None:
    """It runs before the packages are installed, and replaces them during an update."""
    own = {"launcher", "system", "config", "errors", "version"}
    files = [file for file in SOURCE.rglob("*.py") if file.relative_to(SOURCE).parts[0].removesuffix(".py") in own]
    assert len(files) > 15
    for file in [*files, ROOT / "scripts" / "launcher.py"]:
        for name in imports(file):
            top, _, rest = name.partition(".")
            assert top in sys.stdlib_module_names or (top == "pfm" and rest.partition(".")[0] in own), f"{file}: {name}"


def test_money_never_meets_floating_point() -> None:
    for file in (SOURCE / "money").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            assert not (isinstance(node, ast.Constant) and isinstance(node.value, float)), f"{file}: {node.lineno}"
            assert not (isinstance(node, ast.Name) and node.id == "float"), f"{file}: {node.lineno}"


def test_the_version_is_the_same_everywhere() -> None:
    project = tomllib.loads((ROOT / "backend/pyproject.toml").read_text(encoding="utf-8"))
    locked = tomllib.loads((ROOT / "backend/uv.lock").read_text(encoding="utf-8"))
    package = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))
    package_lock = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf-8"))
    own = next(entry for entry in locked["package"] if entry["name"] == project["project"]["name"])
    found = {
        project["project"]["version"], own["version"], package["version"], package_lock["version"],
        package_lock["packages"][""]["version"],
    }  # fmt: skip
    assert found == {VERSION}


def anchors(document: Path) -> set[str]:
    headings = re.findall(r"^#+ (.+)$", document.read_text(encoding="utf-8"), re.MULTILINE)
    plain = [re.sub(r"[^\w\- ]", "", re.sub(r"`", "", heading).lower()).replace(" ", "-") for heading in headings]
    return set(plain)


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda path: path.name)
def test_links_between_documents_work(document: Path) -> None:
    text = re.sub(r"```.*?```", "", document.read_text(encoding="utf-8"), flags=re.DOTALL)
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"[a-z]+:", target):
            continue
        name, _, anchor = target.partition("#")
        file = (document.parent / name).resolve() if name else document
        assert file.exists(), f"{document.name}: {target}"
        assert not anchor or anchor in anchors(file), f"{document.name}: {target}"


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda path: path.name)
def test_scripts_named_in_documents_exist(document: Path) -> None:
    text = document.read_text(encoding="utf-8").replace("\\", "/")
    for name in re.findall(r"\bscripts/[\w/]+\.(?:py|sh|cmd|command)\b", text):
        assert (ROOT / name).exists(), f"{document.name}: {name}"


def test_public_files_do_not_refer_to_private_notes() -> None:
    """docs/internal exists only where the application is developed, and is never published."""
    allowed = {ROOT / name for name in (".gitignore", "backend/tests/repo/test_rules.py")}
    for file in tracked_files():
        if file in allowed or ROOT / "docs" / "internal" in file.parents:
            continue
        text = file.read_bytes().decode("utf-8", errors="replace")
        assert "docs/internal" not in text and "](internal/" not in text, file


def test_line_endings_and_letters_of_scripts() -> None:
    for file in tracked_files():
        content = file.read_bytes()
        if b"\0" in content:
            continue
        lines = content.count(b"\n")
        if file.suffix == ".cmd":
            assert content.count(b"\r\n") == lines, f"{file} needs Windows line endings"
            assert content.isascii(), f"{file} must use only plain letters"
        else:
            assert b"\r" not in content, f"{file} contains Windows line endings"


def test_an_update_may_replace_running_scripts() -> None:
    """Shells read a script while it runs. The step that may replace the script must therefore be the last one."""
    for file in [ROOT / "scripts/run.sh", *(ROOT / "scripts/macos").iterdir()]:
        last = file.read_text(encoding="utf-8").strip().splitlines()[-1]
        assert last.startswith("exec "), file
    run = (ROOT / "scripts/run.cmd").read_text(encoding="utf-8")
    assert len(re.findall(r"launcher\.py.* & call exit /b %%ERRORLEVEL%%$", run, re.MULTILINE)) == 3
    assert (ROOT / "scripts/windows/update.cmd").read_text(encoding="utf-8").strip().endswith("& exit /b")


def test_both_systems_have_the_same_scripts() -> None:
    """They only call the launcher, and pass on every option."""
    calls = {"macos": 'exec sh "$(dirname -- "$0")/../run.sh" {} "$@"', "windows": r"call scripts\run.cmd {} %*"}
    for system, call in calls.items():
        scripts = {file.stem: file.read_text(encoding="utf-8") for file in (ROOT / "scripts" / system).iterdir()}
        assert set(scripts) == COMMANDS
        for command, text in scripts.items():
            assert text.strip().splitlines()[-1].startswith(call.format(command)), f"{command} for {system}"


@pytest.mark.parametrize("command", sorted(COMMANDS))
def test_scripts_really_pass_on_their_options(command: str, tmp_path: Path) -> None:
    """With a harmless program in place of the launcher."""
    folder = tmp_path / "application folder"
    shutil.copytree(ROOT / "scripts", folder / "scripts", ignore=shutil.ignore_patterns("dev", "__pycache__"))
    (folder / "scripts/launcher.py").write_text("import sys\nprint(sys.argv[1:])\n", encoding="utf-8")
    script = ["cmd", "/c", rf"scripts\windows\{command}.cmd"] if sys.platform == "win32" else [
        str(folder / "scripts" / "macos" / f"{command}.command")
    ]  # fmt: skip
    options = ["--shortcut-folder", str(tmp_path / "my shortcuts")]
    done = subprocess.run(
        [*script, *options], cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8"
    )
    assert done.returncode == 0, done.stderr
    assert ast.literal_eval(done.stdout.splitlines()[0]) == [command, *options]


def test_nothing_that_sends_data_is_installed() -> None:
    python = tomllib.loads((ROOT / "backend/uv.lock").read_text(encoding="utf-8"))["package"]
    javascript = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf-8"))["packages"]
    names = [entry["name"] for entry in python] + [name.rpartition("node_modules/")[2] for name in javascript]
    assert len(names) > 50
    assert [name for name in names if SENDS_DATA.search(name)] == []


def test_packages_have_open_licenses() -> None:
    """Every package that users receive may be passed on, whatever license the project itself chooses."""
    lock = tomllib.loads((ROOT / "backend/uv.lock").read_text(encoding="utf-8"))["package"]
    needed, waiting = set(), ["personal-finance-manager"]
    while waiting:
        name = waiting.pop()
        if name not in needed:
            needed.add(name)
            entry = next(entry for entry in lock if entry["name"] == name)
            waiting += [
                item["name"] for item in entry.get("dependencies", []) if "sys_platform" not in item.get("marker", "")
            ]
    for name in needed - {"personal-finance-manager"}:
        data = distribution(name).metadata
        classifiers = [text.rpartition(" :: ")[2] for text in data.get_all("Classifier", []) if "License" in text]
        stated = data.get("License-Expression") or data.get("License") or " ".join(classifiers)
        words = stated.replace("(", "").replace(")", "").replace("The ", "").replace(" License", "").strip()
        assert all(OPEN_LICENSES.match(word) for word in re.split(r" AND | OR ", words)), f"{name}: {stated}"

    packages = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf-8"))["packages"]
    for name, entry in packages.items():
        if name and not entry.get("dev"):
            words = entry["license"].replace("(", "").replace(")", "")
            assert all(OPEN_LICENSES.match(word) for word in re.split(r" AND | OR ", words)), f"{name}: {words}"


def test_github_does_nothing_by_itself() -> None:
    for workflow in (ROOT / ".github/workflows").glob("*.yml"):
        text = workflow.read_text(encoding="utf-8")
        triggers = re.search(r"^on:\n((?:  .*\n|\n)+)", text, re.MULTILINE)
        assert triggers, workflow
        assert re.findall(r"^  (\w+):", triggers[1], re.MULTILINE) == ["workflow_dispatch"]
        assert re.findall(r"uses: (?!\S+@[0-9a-f]{40}\b)", text) == [], "actions must be fixed to a checksum"


def test_the_built_interface_is_not_in_the_source() -> None:
    assert not [file for file in tracked_files() if file.is_relative_to(SOURCE / "web")]


def test_the_release_notes_contain_the_changes_of_one_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "scripts" / "dev"))
    changes_of = importlib.import_module("release").changes_of
    versions = re.findall(r"^## (\d+\.\d+\.\d+)\b", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE)
    assert versions[0] == VERSION
    texts = [changes_of(version) for version in versions]
    assert all("### " in text and "\n## " not in text for text in texts), "each one has its own section"
    assert len(set(texts)) == len(versions)
