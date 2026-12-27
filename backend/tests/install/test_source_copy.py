"""Installing a copy of the main branch, where the interface has to be built on the computer."""

import sys
from pathlib import Path

from .conftest import SERVER_FILE, first_page, git, with_code_after_the_migration, without_that_code

# These stand in for Node.js, so that the test needs no internet. The page they "build" shows the version.
NODE = {
    "node": "#!/bin/sh\necho v24.0.0\n",
    "npm": """#!/bin/sh
if [ "$1" = run ]; then
  mkdir -p ../backend/src/pfm/web
  grep '^VERSION' ../backend/src/pfm/version.py > ../backend/src/pfm/web/index.html
fi
""",
}
NODE_ON_WINDOWS = {
    "node.cmd": "@echo v24.0.0\r\n",
    "npm.cmd": """@if not "%1"=="run" exit /b 0\r
@if not exist ..\\backend\\src\\pfm\\web mkdir ..\\backend\\src\\pfm\\web\r
@findstr /b VERSION ..\\backend\\src\\pfm\\version.py > ..\\backend\\src\\pfm\\web\\index.html\r
""",
}


def test_installing_and_updating(project, applications: Path, install) -> None:
    project.release("1.0.0")
    folder = applications / "source"
    git(applications, "clone", "--quiet", "--branch", "main", str(project.root), str(folder))
    computer = install(folder)
    result = computer.run("setup", "--no-browser", "--no-shortcut")
    assert result.returncode == 1
    assert "without the finished interface" in result.stderr
    assert "install Node.js 24" in result.stderr

    tools = folder / ".tools" / "node"
    tools.mkdir(parents=True)
    for name, text in (NODE_ON_WINDOWS if sys.platform == "win32" else NODE).items():
        (tools / name).write_text(text, encoding="utf-8", newline="")
        (tools / name).chmod(0o755)
    computer.ok("setup", "--no-browser", "--no-shortcut")
    assert "1.0.0" in first_page(computer.state["port"])

    # The old interface returns together with the old version, although Git does not know it.
    project.release("1.1.0", {SERVER_FILE: with_code_after_the_migration('raise RuntimeError("fictional")')})
    result = computer.run("update", "--yes", "--no-browser")
    assert "Version 1.0.0 and your data are back." in result.stderr
    assert "1.0.0" in first_page(computer.state["port"])

    project.release("1.2.0", {SERVER_FILE: without_that_code})
    computer.ok("update", "--yes", "--no-browser")
    assert "1.2.0" in first_page(computer.state["port"])
