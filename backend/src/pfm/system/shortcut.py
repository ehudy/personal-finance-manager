"""A shortcut that starts the application: on the desktop, or in the application menu on Linux."""

import os
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

# The values arrive through the environment, so no quoting rules can break on unusual folder names. The usual way,
# WScript.Shell, does not accept names in Hebrew when Windows is set to English. This one changes an existing file.
_WINDOWS_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$folder = $env:PFM_SHORTCUT_FOLDER
if (-not $folder) { $folder = [Environment]::GetFolderPath('Desktop') }
[void][IO.Directory]::CreateDirectory($folder)
$name = $env:PFM_SHORTCUT_NAME + '.lnk'
$file = Join-Path $folder $name
$isNew = -not (Test-Path -LiteralPath $file)
if ($isNew) { [IO.File]::WriteAllBytes($file, [byte[]]@()) }
try {
    $shortcut = (New-Object -ComObject Shell.Application).NameSpace($folder).ParseName($name).GetLink
    $shortcut.Path = $env:PFM_SHORTCUT_PROGRAM
    $shortcut.Arguments = $env:PFM_SHORTCUT_ARGUMENTS
    $shortcut.WorkingDirectory = $env:PFM_SHORTCUT_START_IN
    $icon = Join-Path $env:PFM_SHORTCUT_START_IN 'icon.ico'
    if (Test-Path -LiteralPath $icon) { $shortcut.SetIconLocation($icon, 0) }
    $shortcut.Save($file)
} catch {
    if ($isNew) { Remove-Item -LiteralPath $file }
    throw
}
Write-Output $file
"""


def mac_file(command: Sequence[str]) -> str:
    return (
        "#!/bin/sh\n"
        "# Created by the setup of Personal Finance Manager. It may be moved or deleted.\n"
        f"if [ ! -x {shlex.quote(command[0])} ]; then\n"
        "  echo 'The application was moved or deleted. Run its setup again.'\n"
        "  exit 1\n"
        "fi\n"
        f"{shlex.join(command)} && echo 'You can close this window.'\n"
    )


def linux_file(name: str, command: Sequence[str]) -> str:
    def quoted(part: str) -> str:
        return '"' + "".join("\\" + c if c in '"`$\\' else c for c in part).replace("%", "%%") + '"'

    lines = ["[Desktop Entry]", "Type=Application", f"Name={name}", f"Exec={' '.join(map(quoted, command))}"]
    return "\n".join([*lines, "Terminal=false", "Categories=Office;Finance;"]) + "\n"


def create_shortcut(name: str, command: Sequence[str], *, start_in: Path, folder: Path | None = None) -> Path:
    """Create or replace the shortcut and return its location."""
    if sys.platform == "win32":
        values = {
            "PFM_SHORTCUT_NAME": name,
            "PFM_SHORTCUT_PROGRAM": command[0],
            "PFM_SHORTCUT_ARGUMENTS": subprocess.list2cmdline(command[1:]),
            "PFM_SHORTCUT_START_IN": str(start_in),
            "PFM_SHORTCUT_FOLDER": str(folder or ""),
        }
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_SCRIPT],
            env={**os.environ, **values}, capture_output=True, encoding="utf-8", timeout=60, errors="replace",
        )  # fmt: skip
        if result.returncode != 0:
            raise OSError(result.stderr.strip() or "PowerShell could not create the shortcut")
        return Path(result.stdout.strip())
    if sys.platform == "darwin":
        file = (folder or Path.home() / "Desktop") / f"{name}.command"
        text = mac_file(command)
    else:
        file = (folder or Path.home() / ".local/share/applications") / "personal-finance-manager.desktop"
        text = linux_file(name, command)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    file.chmod(0o755)
    return file
