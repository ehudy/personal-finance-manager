"""Serving the finished interface."""

from pathlib import Path

import pytest
from starlette.applications import Starlette

from pfm.api.interface import TYPES, WEB, Interface
from pfm.errors import Problem


@pytest.fixture
def built(home: Path) -> Interface:
    (home / "assets").mkdir()
    (home / "index.html").write_text("page", encoding="utf-8")
    (home / "assets" / "index-abc.js").write_text("script", encoding="utf-8")
    (home / "notes.txt").write_text("not part of the interface", encoding="utf-8")
    return Interface(home)


def test_files_and_pages(built: Interface) -> None:
    script = built._answer("assets/index-abc.js")
    assert script.headers["content-type"].startswith("text/javascript")
    assert "immutable" in script.headers["cache-control"]
    for path in ("", "index.html", "accounts", "accounts/5"):
        page = built._answer(path)
        assert page.headers["content-type"].startswith("text/html")
        assert "cache-control" not in page.headers


def test_a_newer_build_does_not_disturb_a_running_server(built: Interface, home: Path) -> None:
    (home / "assets" / "index-abc.js").unlink()
    (home / "index.html").write_text("newer page", encoding="utf-8")
    assert built._answer("assets/index-abc.js").body == b"script"
    assert built._answer("accounts").body == b"page"


@pytest.mark.parametrize("path", ["assets/other.js", "notes.txt", "favicon.ico", "api", "api/unknown", "../index.html"])
def test_anything_else_does_not_exist(built: Interface, path: str) -> None:
    with pytest.raises(Problem) as problem:
        built._answer(path)
    assert problem.value.status == 404


def test_a_missing_interface_is_explained(home: Path) -> None:
    answer = Interface(home / "missing")._answer("")
    assert answer.status_code == 503
    assert b"not been built" in answer.body


def test_every_file_of_the_real_interface_can_be_served() -> None:
    if not WEB.exists():
        pytest.skip("the interface is not built")
    assert {file.suffix for file in WEB.rglob("*") if file.is_file()} <= set(TYPES)
    assert isinstance(Starlette(), Starlette)
