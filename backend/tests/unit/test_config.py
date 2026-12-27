import sys
from pathlib import Path

import pytest

from pfm.config import Environment, load_settings
from pfm.errors import Problem


def env(home: Path, name: str = "test") -> dict[str, str]:
    return {"PFM_ENV": name, "PFM_HOME": str(home)}


def test_defaults() -> None:
    production = load_settings({})
    development = load_settings({"PFM_ENV": "development"})
    assert (production.environment, production.port) == (Environment.PRODUCTION, 8080)
    assert (development.environment, development.port) == (Environment.DEVELOPMENT, 8090)
    assert development.home.name == production.home.name + "-dev"
    assert production.home == production.data


def test_the_demo_has_places_of_its_own() -> None:
    """Nothing of it may ever be in a place that real data uses."""
    demo, others = load_settings({"PFM_ENV": "demo"}), [load_settings({}), load_settings({"PFM_ENV": "development"})]
    assert (demo.environment, demo.port, demo.home.name) == (Environment.DEMO, 8095, others[0].home.name + "-demo")
    for other in others:
        assert demo.port != other.port
        for folder in ("home", "data", "default_backup_folder"):
            assert getattr(demo, folder) != getattr(other, folder)


def test_tests_cannot_run_without_their_own_folder() -> None:
    with pytest.raises(Problem) as problem:
        load_settings({"PFM_ENV": "test"})
    assert problem.value.code == "test_without_home"


def test_the_settings_file(home: Path) -> None:
    other = home / "Other place"
    # Windows Notepad may add an invisible mark at the start.
    (home / "config.toml").write_text(f"port = 9001\ndata_folder = '{other}'\n", encoding="utf-8-sig")
    settings = load_settings(env(home, "production"))
    assert settings.port == 9001
    assert settings.data == other
    assert settings.database.parent == other
    assert settings.home == home


@pytest.mark.parametrize(
    "text",
    [
        "port = 80",
        "port = 70000",
        "port = '8080'",
        "port = true",
        "prot = 8080",
        "data_folder = 'x'",
        "port =",
        "\x00",
        "repository = 'https://github.com/owner/name'",
        "repository = 'owner'",
        "repository = '../x'",
        "repository = 1",
    ],
)
def test_mistakes_are_explained(home: Path, text: str) -> None:
    (home / "config.toml").write_text(text, encoding="utf-8")
    with pytest.raises(Problem) as problem:
        load_settings(env(home))
    assert problem.value.code == "config_invalid"
    assert "config.toml" in problem.value.advice


def test_the_example_file_changes_nothing(home: Path) -> None:
    example = Path(__file__).parents[3] / "config.example.toml"
    (home / "config.toml").write_bytes(example.read_bytes())
    assert load_settings(env(home, "production")).port == 8080


def test_the_example_values_are_valid(home: Path) -> None:
    example = (Path(__file__).parents[3] / "config.example.toml").read_text(encoding="utf-8")
    active = "\n".join(line.removeprefix("# ") for line in example.splitlines() if " = " in line)
    if sys.platform == "win32":
        active = active.replace("/Volumes/Data/Finance", r"D:\Finance")
    (home / "config.toml").write_text(active, encoding="utf-8")
    assert (load_settings(env(home)).port, load_settings(env(home)).repository) == (
        8080,
        "owner/personal-finance-manager",
    )
