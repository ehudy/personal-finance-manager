"""Makes standalone packages, which need neither uv, Git nor Python, and no internet. Nothing is published.

package.py                         the package for this computer, in dist/
package.py --for windows-x86_64    for another system. Several can be named, see TARGETS
package.py --release               everything for a release on GitHub, in dist/release-VERSION/. Needs a Mac

A package is a release together with a complete Python. Python and its packages are the same as in an ordinary
installation, with the checksums of uv.lock. Only the package for the system of this computer is tried out.
"""

import argparse
import compileall
import os
import platform
import plistlib
import py_compile
import re
import shutil
import struct
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from release import (
    NAME,
    build_interface,
    changes_of,
    checked_version,
    interface_files,
    make_archives,
    source_files,
    write_checksums,
)  # fmt: skip
from tools import BACKEND, REPOSITORY, ROOT, Problem, run, run_script

TITLE = "Personal Finance Manager"
PARTS = Path(__file__).parent / "package_files"
PYTHONS = (ROOT / ".tools" / "packages").resolve()
# What the application itself needs. The rest of a release is for people who read or change it.
WANTED = re.compile(
    r"backend/src/|scripts/(?!dev/)|config\.example\.toml$|CHANGELOG\.md$|LICENSE|THIRD_PARTY_NOTICES\.md$"
    r"|docs/(USER_GUIDE|INSTALLATION|INSTALL_WINDOWS|BACKUP_RESTORE|MIGRATION_GUIDE|SECURITY)\.md$"  # named in messages
)
# Parts of Python that the application never uses. Mac and Windows do not distinguish between "lib" and "Lib".
UNUSED = (
    "BUILD", "include", "share", "libs", "tcl", "Scripts", "python", "bin/*config", "bin/idle*", "bin/pip*",
    "bin/pydoc*", "lib/pkgconfig", "lib/libpython*", "lib/itcl*", "lib/libtcl*", "lib/tcl*", "lib/tk*",
    "lib/thread[0-9]*", "DLLs/_test*", "DLLs/_tkinter*", "DLLs/tcl*", "DLLs/tk*", "{lib}/ensurepip", "{lib}/idlelib",
    "{lib}/test", "{lib}/tkinter", "{lib}/turtledemo", "{lib}/config-*", "{lib}/lib-dynload/_test*",
    "{lib}/lib-dynload/_tkinter*",
    "{lib}/site-packages/*",
)  # fmt: skip


@dataclass(frozen=True)
class Target:
    wheels: str  # the name of the system for the packages of Python
    computer: str

    lib: str = "lib/python3.14"


TARGETS = {
    "macos-x86_64": Target("x86_64-apple-darwin", "a Mac with an Intel processor"),
    "macos-aarch64": Target("aarch64-apple-darwin", "a Mac with an Apple processor"),
    "windows-x86_64": Target("x86_64-pc-windows-msvc", "Windows", lib="Lib"),
}


def this_computer() -> str:
    system = {"darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform)
    machine = {"arm64": "aarch64", "AMD64": "x86_64"}.get(platform.machine(), platform.machine())
    return f"{system}-{machine}"


def add_python(name: str, target: Target, place: Path) -> None:
    """A complete Python with the locked packages, without anything that belongs to this computer."""
    version = platform.python_version()
    release = f"cpython-{version}-{name}-none"
    if not (PYTHONS / release).exists():
        env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(PYTHONS)}
        command = ["uv", "python", "install", "--no-bin", "--no-registry", release]
        run(command, folder=ROOT, env=env, what="Downloading Python")
    shutil.copytree(PYTHONS / release, place, symlinks=True)
    for pattern in UNUSED:
        for unused in list(place.glob(pattern.format(lib=target.lib))):
            if unused.is_dir() and not unused.is_symlink():
                shutil.rmtree(unused)
            else:
                unused.unlink()
    for settings in (place / target.lib).glob("_sysconfig*"):  # where uv has put it on this computer
        text = settings.read_text(encoding="utf-8").replace(str(PYTHONS / release), "/python")
        settings.write_text(text, encoding="utf-8", newline="\n")
    packages = place / target.lib / "site-packages"
    with tempfile.TemporaryDirectory() as folder:
        wanted = Path(folder) / "requirements.txt"
        command = ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--output-file", str(wanted)]
        run(command, folder=BACKEND, what="Reading the list of packages")
        run(
            ["uv", "pip", "install", "--target", str(packages), "--python", sys.executable, "--python-version", "3.14",
             "--python-platform", target.wheels, "--only-binary", ":all:", "--require-hashes", "--no-deps",
             "--link-mode", "copy", "--requirement", str(wanted)],
            folder=ROOT, what="Installing the packages",
        )  # fmt: skip
    shutil.rmtree(packages / "bin", ignore_errors=True)  # commands with the path of this computer
    source = os.path.relpath(place.parent / "backend" / "src", packages)
    (packages / "pfm.pth").write_text(f"{Path(source).as_posix()}\n", encoding="utf-8", newline="\n")


def add_application(name: str, target: Target, place: Path) -> None:
    """The folder of the application, as in a release, but complete."""
    for path, file in (source_files() | interface_files()).items():
        if WANTED.match(path):
            (place / path).parent.mkdir(parents=True, exist_ok=True)
            (place / path).write_bytes(file.content)
            (place / path).chmod(0o755 if file.executable else 0o644)
    add_python(name, target, place / "python")
    # Compiled once and for all: on a Mac, a signed application must not change when it runs.
    compileall.compile_dir(
        place, quiet=2, force=True, workers=0, stripdir=str(place), prependdir=TITLE,
        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
    )  # fmt: skip
    folders = {ROOT, place.parent.resolve()}
    # Python and its packages are built in home folders of these names, and the tests on GitHub run in them too.
    if Path.home().name not in {"runner", "runneradmin"}:
        folders.add(Path.home())
    personal = [os.fsencode(folder) for folder in folders]
    for packed in place.rglob("*"):
        if packed.is_file() and any(folder in packed.read_bytes() for folder in personal):
            raise Problem("path_in_package", f"{packed.relative_to(place)} contains the path of a folder here.")


def try_out(place: Path) -> None:
    python = place / "python" / ("python.exe" if sys.platform == "win32" else "bin/python3")
    env = {name: value for name, value in os.environ.items() if name in {"SYSTEMROOT", "TEMP", "TMPDIR"}}
    run([str(python), "-I", "-c", "import pfm.server"], folder=place, env=env, what="Trying the package")


def write_script(file: Path, name: str, **values: str) -> None:
    text = (PARTS / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace(f"{{{key}}}", value)
    ending = "\r\n" if file.suffix in {".cmd", ".txt"} else "\n"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8", newline=ending)
    file.chmod(0o644 if file.suffix in {".txt", ".md"} else 0o755)


def draw_icon(file: Path) -> None:
    """From the icon of the interface, in the sizes that a Mac asks for, with a margin as other applications have."""
    with tempfile.TemporaryDirectory() as folder:
        pictures = Path(folder) / "icon.iconset"
        pictures.mkdir()
        for size in (16, 32, 128, 256):
            for times, ending in ((1, ""), (2, "@2x")):
                whole = size * times
                inner = str(whole if whole < 64 else round(whole * 0.82))
                run(
                    ["sips", "-s", "format", "png", "-z", inner, inner, "--padToHeightWidth", str(whole), str(whole),
                     str(ROOT / "frontend" / "public" / "icon.svg"),
                     "--out", str(pictures / f"icon_{size}x{size}{ending}.png")],
                    folder=ROOT, what="Drawing the icon",
                )  # fmt: skip
        run(["iconutil", "-c", "icns", str(pictures), "-o", str(file)], folder=ROOT, what="Making the icon")


def draw_windows_icon(file: Path) -> None:
    """One file with a picture for each size that Windows asks for. The pictures inside are ordinary PNG files."""
    pictures = []
    with tempfile.TemporaryDirectory() as folder:
        for size in (16, 32, 48, 256):
            picture = Path(folder) / f"{size}.png"
            command = ["sips", "-s", "format", "png", "-z", str(size), str(size)]
            icon = ROOT / "frontend" / "public" / "icon.svg"
            run([*command, str(icon), "--out", str(picture)], folder=ROOT, what="Drawing the icon")
            pictures.append((size, picture.read_bytes()))
    place = 6 + 16 * len(pictures)
    head = struct.pack("<HHH", 0, 1, len(pictures))
    for size, picture_bytes in pictures:
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(picture_bytes), place)
        place += len(picture_bytes)
    file.write_bytes(head + b"".join(one for _, one in pictures))


def make_mac_app(folder: Path, title: str, script: str, version: str, machine: str) -> Path:
    contents = folder / f"{title}.app" / "Contents"
    write_script(contents / "MacOS" / "start", script)
    (contents / "Resources").mkdir(exist_ok=True)
    draw_icon(contents / "Resources" / "icon.icns")
    why = "This is needed only if you keep backups there."
    details = {
        "CFBundleDevelopmentRegion": "en",
        "CFBundleDisplayName": title,
        "CFBundleExecutable": "start",
        "CFBundleIconFile": "icon",
        "CFBundleIdentifier": f"local.{title.lower().replace(' ', '-')}",
        "CFBundleName": title,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "LSArchitecturePriority": [{"aarch64": "arm64"}.get(machine, machine)],
        "LSMinimumSystemVersion": "13.0",
        "NSDesktopFolderUsageDescription": why,
        "NSDocumentsFolderUsageDescription": why,
        "NSDownloadsFolderUsageDescription": why,
        "NSRemovableVolumesUsageDescription": why,
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(details))
    return contents


def sign(contents: Path) -> None:
    """Without a paid certificate. The Mac can still see whether the application was damaged or changed."""
    app = str(contents.parent)
    run(["codesign", "--force", "--sign", "-", app], folder=ROOT, what="Signing the application")
    run(["codesign", "--verify", "--strict", app], folder=ROOT, what="Checking the signature")


def make_disk_image(name: str, target: Target, version: str, folder: Path, file: Path) -> None:
    machine = name.partition("-")[2]
    contents = make_mac_app(folder, TITLE, "start.sh", version, machine)
    application = contents / "Resources" / "app"
    add_application(name, target, application)
    if name == this_computer():
        try_out(application)
    sign(contents)
    sign(make_mac_app(folder, f"{TITLE} Demo", "demo.sh", version, machine))
    write_script(folder / "Read me first.txt", "read_me_mac.txt", version=version, computer=target.computer)
    (folder / "Applications").symlink_to("/Applications")
    command = ["hdiutil", "create", "-quiet", "-ov", "-fs", "HFS+", "-format", "UDZO", "-volname", f"{TITLE} {version}"]
    run([*command, "-srcfolder", str(folder), str(file)], folder=ROOT, what="Making the disk image")


def make_zip(name: str, target: Target, version: str, folder: Path, file: Path) -> None:
    top = folder / f"{NAME}-{version}"
    add_application(name, target, top)
    if name == this_computer():
        try_out(top)
    if sys.platform == "darwin":  # elsewhere there is no tool for it, and the shortcut keeps a plain icon
        draw_windows_icon(top / "icon.ico")
    for script in ("Set up.cmd", "Demo.cmd"):
        write_script(top / script, script)
    write_script(top / "Read me first.txt", "read_me_windows.txt", version=version, computer=target.computer)
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(top.rglob("*")):
            archive.write(path, path.relative_to(folder))


def make_package(name: str, version: str, dist: Path) -> Path:
    target = TARGETS[name]
    is_mac = name.startswith("macos")
    if is_mac and sys.platform != "darwin":
        raise Problem("needs_a_mac", "A package for the Mac can only be made on a Mac.")
    dist.mkdir(parents=True, exist_ok=True)
    file = dist / f"{NAME}-{version}-{name}.{'dmg' if is_mac else 'zip'}"
    with tempfile.TemporaryDirectory() as folder:
        (make_disk_image if is_mac else make_zip)(name, target, version, Path(folder), file)
    return file


def make_release(version: str) -> Path:
    """What is uploaded to a release on GitHub: the packages, the archive for other systems, checksums and the text."""
    folder = ROOT / "dist" / f"release-{version}"
    shutil.rmtree(folder, ignore_errors=True)
    files = [make_package(name, version, folder) for name in TARGETS]
    archive = make_archives(version)[1]
    files.append(folder / archive.name)
    shutil.copyfile(archive, files[-1])
    write_checksums(files, folder / "SHA256SUMS.txt")
    if not REPOSITORY:
        print("The address of the project on GitHub is still missing in backend/src/pfm/version.py.", flush=True)
    write_script(
        folder / "RELEASE_NOTES.md", "release_notes.md",
        version=version, changes=changes_of(version), repository=REPOSITORY or "OWNER/NAME",
    )  # fmt: skip
    return folder


def main() -> int:
    parser = argparse.ArgumentParser(description="Make standalone packages. Nothing is published.")
    parser.add_argument("--for", dest="names", nargs="+", choices=sorted(TARGETS), default=[this_computer()])
    parser.add_argument("--release", action="store_true", help="everything for a release on GitHub")
    parser.add_argument("--keep-interface", action="store_true", help="use the interface that is already built")
    options = parser.parse_args()
    if unknown := set(options.names) - set(TARGETS):
        raise Problem("no_such_package", f"There is no package for {', '.join(unknown)}.", "Use a release archive.")
    version = checked_version()
    if not options.keep_interface:
        build_interface()
    if options.release:
        print(make_release(version))
        return 0
    for name in options.names:
        file = make_package(name, version, ROOT / "dist")
        write_checksums([file], file.with_name(f"{file.name}.sha256"))
        print(file, flush=True)
    return 0


if __name__ == "__main__":
    run_script(main)
