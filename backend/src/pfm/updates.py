"""Is there a newer version? GitHub is asked when the user presses the button, and at no other time.

The question contains only the name of the project. Nothing is downloaded or installed by the application itself: the
user downloads the package with the browser, and the page compares its checksum with the published one.
"""

import json
import logging
import re
import urllib.error

from pydantic import BaseModel

from pfm import online
from pfm.errors import Problem
from pfm.system import package_file

log = logging.getLogger("pfm.updates")

API = "https://api.github.com/repos/"
SITE = "https://github.com/"
_LARGEST_ANSWER = 5_000_000
_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
_CHECKSUM = re.compile(r"sha256:([0-9a-f]{64})")


class ReleaseFile(BaseModel):
    """The package for this computer."""

    name: str
    address: str
    size_bytes: int
    sha256: str | None  # as published. Without it, the file cannot be compared


class Release(BaseModel):
    version: str
    published_at: str
    page: str  # with the release notes and all files
    is_newer: bool
    file: ReleaseFile | None


class UpdateCheck(BaseModel):
    newest: Release | None  # None if nothing has been published there yet


def _numbers(version: str) -> tuple[int, ...]:
    match = _VERSION.fullmatch(version)
    if match is None:
        raise ValueError("this is not a version number")
    return tuple(map(int, match.groups()))


def _on_github(address: str) -> str:
    """The page shows these addresses as links, so they must not lead anywhere else."""
    if not address.startswith(SITE):
        raise ValueError("the address is not on GitHub")
    return address


def _read(answer: bytes, installed: str) -> Release:
    release = json.loads(answer)
    version = ".".join(map(str, _numbers(release["tag_name"])))
    wanted = package_file(version)
    file = None
    for one in release["assets"]:
        if one["name"] == wanted:
            checksum = _CHECKSUM.fullmatch(one.get("digest") or "")
            file = ReleaseFile(
                name=one["name"], address=_on_github(one["browser_download_url"]), size_bytes=one["size"],
                sha256=checksum[1] if checksum else None,
            )  # fmt: skip
    return Release(
        version=version, published_at=release["published_at"], page=_on_github(release["html_url"]),
        is_newer=_numbers(version) > _numbers(installed), file=file,
    )  # fmt: skip


def _unavailable(title: str, advice: str) -> Problem:
    return Problem("updates_unavailable", title, advice, status=502)


def check(repository: str, installed: str) -> UpdateCheck:
    if not repository:
        raise Problem(
            "no_repository",
            "This copy does not know yet where new versions are published.",
            "Ask the person who gave you the application. INSTALLATION.md, section 6, explains the setting.",
            status=409,
        )
    later = "Your installed version works as before. Try again later."
    try:
        answer = online.fetch(
            f"{API}{repository}/releases/latest", largest=_LARGEST_ANSWER, accept="application/vnd.github+json"
        )
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404:
            return UpdateCheck(newest=None)
        log.warning("GitHub answered with status %s", error.code)
        if error.code in (403, 429):
            raise _unavailable("GitHub was asked too often from this connection.", "Try again in an hour.") from None
        raise _unavailable("GitHub did not give an answer.", later) from None
    except (OSError, ValueError) as error:
        log.warning("GitHub could not be reached: %s", type(error).__name__)
        advice = f"Check the connection to the internet. {later}"
        raise _unavailable("GitHub could not be reached.", advice) from None
    try:
        return UpdateCheck(newest=_read(answer, installed))
    except (KeyError, TypeError, ValueError) as error:
        log.warning("the answer of GitHub was not understood: %s", type(error).__name__)
        raise _unavailable("The answer of GitHub was not understood.", later) from None
