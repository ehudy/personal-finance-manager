"""Where application data belongs on each system, and which places are unsafe for it.

The rules are written as functions of the system name, the environment and the home folder, so that
the rules for Windows and Linux can also be tested on a Mac.
"""

import contextlib
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path, PurePath

NETWORK_FILE_SYSTEMS = {
    "9p", "afpfs", "cifs", "davfs", "davfs2", "ftp", "fuse.rclone", "fuse.sshfs", "nfs", "nfs4",
    "smb2", "smb3", "smbfs", "webdav",
}  # fmt: skip


def data_folder_for(system: str, env: Mapping[str, str], home: PurePath) -> PurePath:
    path = type(home)
    if system == "win32":
        base = env.get("LOCALAPPDATA")
        return (path(base) if base else home / "AppData" / "Local") / "PersonalFinanceManager"
    if system == "darwin":
        return home / "Library" / "Application Support" / "PersonalFinanceManager"
    base = env.get("XDG_DATA_HOME", "")
    root = path(base) if base and path(base).is_absolute() else home / ".local" / "share"
    return root / "personal-finance-manager"


def is_read_only(folder: Path) -> bool:
    """True on the disk image of a package, and where macOS runs a downloaded program that was not moved yet."""
    return sys.platform != "win32" and bool(os.statvfs(folder).f_flag & os.ST_RDONLY)


def default_data_folder() -> Path:
    return Path(data_folder_for(sys.platform, os.environ, Path.home()))


def synced_by(
    folder: PurePath, system: str, env: Mapping[str, str], home: PurePath, *, icloud_documents: bool = False
) -> str | None:
    """The name of the cloud service that synchronizes this folder, if it is a known one."""
    path = type(folder)
    parts = [part.casefold() for part in folder.parts]
    if system == "win32":
        roots = (env.get(name) for name in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"))
        if any(root and folder.is_relative_to(path(root)) for root in roots):
            return "OneDrive"
        if len(parts) > 1 and parts[1] in {"my drive", "shared drives"}:
            return "Google Drive"
    if system == "darwin":
        if folder.is_relative_to(home / "Library" / "Mobile Documents"):
            return "iCloud"
        if folder.is_relative_to(home / "Library" / "CloudStorage"):
            return "a cloud service"
        if icloud_documents and any(folder.is_relative_to(home / name) for name in ("Desktop", "Documents")):
            return "iCloud"
    for part in parts:
        if part.startswith("onedrive"):
            return "OneDrive"
        if part == "dropbox" or part.startswith("dropbox ("):
            return "Dropbox"
        if part in {"google drive", "googledrive"}:
            return "Google Drive"
        if part in {"iclouddrive", "icloud drive"}:
            return "iCloud"
    return None


def network_mounts(system: str, text: str) -> list[str]:
    """Folders on other computers, from the system's own list of mounted disks."""
    found = []
    for line in text.splitlines():
        if system == "darwin":
            match = re.match(r"^.* on (/.*) \(([\w.]+)", line)
            if match and match[2] in NETWORK_FILE_SYSTEMS:
                found.append(match[1])
        else:
            fields = line.split(" ")
            if len(fields) > 2 and fields[2] in NETWORK_FILE_SYSTEMS:
                found.append(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[1]))
    return found


def _on_network(folder: Path) -> bool:
    if sys.platform == "win32":
        import ctypes

        drive_remote = 4
        root = folder.drive + "\\"
        return folder.drive.startswith("\\\\") or ctypes.windll.kernel32.GetDriveTypeW(root) == drive_remote
    try:
        if sys.platform == "darwin":
            text = subprocess.run(["/sbin/mount"], capture_output=True, text=True, timeout=10).stdout
        else:
            text = Path("/proc/self/mounts").read_text(encoding="utf-8", errors="surrogateescape")
    except OSError, subprocess.SubprocessError:
        return False
    return any(folder.is_relative_to(mount) for mount in network_mounts(sys.platform, text))


def storage_places() -> list[tuple[str, Path]]:
    """Where a user looks for folders: their own one, and every connected disk."""
    places = [("Your folder", Path.home())]
    if sys.platform == "win32":
        return places + [(drive, Path(drive)) for drive in os.listdrives()]
    if sys.platform == "darwin":
        parents = [Path("/Volumes")]
    else:
        user = Path.home().name
        parents = [Path("/media") / user, Path("/run/media") / user, Path("/mnt")]
    for parent in parents:
        with contextlib.suppress(OSError):
            disks = sorted(disk for disk in parent.iterdir() if disk.is_dir() and not disk.name.startswith("."))
            places += [(disk.name, disk) for disk in disks if not disk.is_symlink()]  # a link leads to the main disk
    return places


def storage_problem(folder: Path) -> str | None:
    """Why this folder must not hold a live database, or None if it may."""
    folder = folder.expanduser().resolve()
    home = Path.home()
    icloud = (home / "Library/Mobile Documents/com~apple~CloudDocs/Documents").exists()
    service = synced_by(folder, sys.platform, os.environ, home, icloud_documents=icloud)
    if service:
        return f"This folder is synchronized by {service}."
    if _on_network(folder):
        return "This folder is on another computer or a network drive."
    return None
