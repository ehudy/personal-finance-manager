import os
import subprocess
import sys
from pathlib import Path

from pfm.launcher.application import Application, forget_compiled_files


def test_the_application_folder_is_found() -> None:
    root = Application.here().root
    assert (root / "scripts" / "launcher.py").exists()
    assert Application.here().backend == root / "backend"


def test_python_never_runs_an_earlier_version(home: Path) -> None:
    """Two versions of a file with the same size and time, as after a failed update."""
    source = home / "package" / "version.py"
    source.parent.mkdir()

    def run(version: int) -> str:
        source.write_text(f"VERSION = {version}\n", encoding="utf-8")
        os.utime(source, (1_700_000_000, 1_700_000_000))
        code = "import sys; sys.path.insert(0, sys.argv[1]); import version; print(version.VERSION)"
        return subprocess.run(
            [sys.executable, "-I", "-c", code, str(source.parent)], capture_output=True, encoding="utf-8", check=True
        ).stdout.strip()

    assert run(1) == "1"
    assert run(2) == "1", "Python has become careful by itself, so forget_compiled_files is no longer needed"
    forget_compiled_files(home)
    assert run(2) == "2"
