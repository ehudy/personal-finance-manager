"""Looking for a new version. GitHub is only played here: no test reaches the internet."""

import io
import json
import logging
import urllib.error
import urllib.request
from typing import Any

import pytest

from pfm import online, updates
from pfm.errors import Problem
from pfm.system.tools import package_file_for

PROJECT = "example/personal-finance-manager"
PAGES = f"https://github.com/{PROJECT}/releases"
CHECKSUM = "ab" * 32


def package_file(version: str) -> str | None:
    """Always the one for Windows, because there is none for Linux."""
    return package_file_for("win32", "AMD64", "", version)


def release(version: str = "2.3.4", **changes: Any) -> dict[str, Any]:
    """In the form that the real service gave on 27 December 2026, with other files beside the wanted one."""
    names = [f"personal-finance-manager-{version}.tar.gz", "SHA256SUMS.txt", str(package_file(version))]
    return {
        "tag_name": f"v{version}", "html_url": f"{PAGES}/tag/v{version}", "published_at": "2027-01-02T10:00:00Z",
        "assets": [
            {"name": name, "size": 36_000_000, "digest": f"sha256:{CHECKSUM}",
             "browser_download_url": f"{PAGES}/download/v{version}/{name}"}
            for name in names
        ],
        **changes,
    }  # fmt: skip


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What it answers, and what it was asked."""
    played: dict[str, Any] = {"answer": release(), "asked": []}

    def fetch(address: str, **options: Any) -> bytes:
        played["asked"].append((address, sorted(options)))
        if isinstance(played["answer"], Exception):
            raise played["answer"]
        return json.dumps(played["answer"]).encode()

    monkeypatch.setattr(online, "fetch", fetch)
    monkeypatch.setattr(updates, "package_file", package_file)
    return played


def problem_of(repository: str = PROJECT) -> Problem:
    with pytest.raises(Problem) as problem:
        updates.check(repository, "1.0.0")
    return problem.value


def test_a_newer_version_with_the_file_for_this_computer(github) -> None:
    newest = updates.check(PROJECT, "2.3.3").newest
    assert newest and newest.file
    assert (newest.version, newest.is_newer, newest.page) == ("2.3.4", True, f"{PAGES}/tag/v2.3.4")
    assert (newest.file.name, newest.file.sha256) == (package_file("2.3.4"), CHECKSUM)
    assert newest.file.address == f"{PAGES}/download/v2.3.4/{newest.file.name}"
    # The question names the project, and nothing else.
    assert github["asked"] == [
        ("https://api.github.com/repos/example/personal-finance-manager/releases/latest", ["accept", "largest"])
    ]


@pytest.mark.parametrize(
    ("installed", "is_newer"), [("2.3.4", False), ("2.10.0", False), ("2.3.10", False), ("2.3.3", True)]
)
def test_versions_are_compared_as_numbers(github, installed: str, is_newer: bool) -> None:
    newest = updates.check(PROJECT, installed).newest
    assert newest and newest.is_newer is is_newer


def test_a_release_without_what_is_needed(github) -> None:
    github["answer"] = release(assets=[])
    newest = updates.check(PROJECT, "1.0.0").newest
    assert newest and newest.file is None
    for missing in (None, "md5:12", "sha256:12"):
        github["answer"] = release()
        github["answer"]["assets"][2]["digest"] = missing
        newest = updates.check(PROJECT, "1.0.0").newest
        assert newest and newest.file and newest.file.sha256 is None


def test_an_answer_that_cannot_be_trusted_is_refused(github) -> None:
    other = release()
    other["assets"][2]["browser_download_url"] = "https://example.com/personal-finance-manager.zip"
    for answer in (
        {}, [], release(tag_name="nightly"), release(html_url="https://github.com.example.com/x"),
        release(html_url="javascript:alert(1)"), release(assets=None), other,
    ):  # fmt: skip
        github["answer"] = answer
        assert problem_of().title == "The answer of GitHub was not understood."


def test_without_a_connection_or_an_answer(github, monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(status: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError("", status, "", None, io.BytesIO())  # type: ignore[arg-type]

    github["answer"] = refused(404)
    assert updates.check(PROJECT, "1.0.0").newest is None
    for answer, title in (
        (refused(403), "GitHub was asked too often from this connection."),
        (refused(500), "GitHub did not give an answer."),
        (urllib.error.URLError("no connection"), "GitHub could not be reached."),
        (TimeoutError(), "GitHub could not be reached."),
    ):
        github["answer"] = answer
        problem = problem_of()
        assert (problem.code, problem.title) == ("updates_unavailable", title)


def test_really_without_a_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updates, "API", "https://127.0.0.1:9/")  # nobody answers there
    assert problem_of().title == "GitHub could not be reached."


def test_the_page_asks_and_the_log_says_nothing_about_it(running_household, github, caplog) -> None:
    caplog.set_level(logging.INFO)
    page = running_household.as_page()
    object.__setattr__(running_household.settings, "repository", "")
    problem = page("POST", "updates/check", None, 409)
    assert (problem["code"], github["asked"]) == ("no_repository", [])
    object.__setattr__(running_household.settings, "repository", PROJECT)
    answer = page("POST", "updates/check", None, 200)
    assert (answer["newest"]["version"], answer["newest"]["is_newer"]) == ("2.3.4", True)
    assert "example" not in caplog.text


def test_only_a_redirection_within_the_site_is_followed() -> None:
    """GitHub sends one after a project was renamed."""
    request = urllib.request.Request("https://api.github.com/repos/old/name/releases/latest")
    to = online._SameSite().redirect_request
    new = to(request, io.BytesIO(), 301, "", {}, "https://api.github.com/repositories/1/releases/latest")
    assert new and new.full_url == "https://api.github.com/repositories/1/releases/latest"
    for other in ("https://example.com/", "http://api.github.com/repositories/1", "https://api.github.com:8443/"):
        assert to(request, io.BytesIO(), 301, "", {}, other) is None


def test_the_file_for_each_computer() -> None:
    name = "personal-finance-manager-1.2.3"
    intel, apple = "Darwin Kernel Version 24 RELEASE_X86_64", "Darwin Kernel Version 24 RELEASE_ARM64_T8103"
    for system, machine, kernel, wanted in (
        ("win32", "AMD64", "10.0.26100", f"{name}-windows-x86_64.zip"),
        ("win32", "ARM64", "10.0.26100", f"{name}-windows-x86_64.zip"),
        ("darwin", "x86_64", intel, f"{name}-macos-x86_64.dmg"),
        ("darwin", "arm64", apple, f"{name}-macos-aarch64.dmg"),
        ("darwin", "x86_64", apple, f"{name}-macos-aarch64.dmg"),
        ("linux", "x86_64", "", None),
    ):
        assert package_file_for(system, machine, kernel, "1.2.3") == wanted
