"""Shared test tools. Every test works in a temporary folder with fictional data."""

import contextlib
import errno
import http.client
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from household import Household
from pfm.activity import Activity, WhenUnused
from pfm.api import Context, create_app
from pfm.backup.service import Backups
from pfm.config import Environment, Settings, load_settings
from pfm.db.connection import Database, connect_file
from pfm.db.migrate import prepare_database
from pfm.logs import start_logging
from pfm.security import Keys
from pfm.system import default_data_folder, loopback_socket

ROOT = Path(__file__).parents[2]
# Nothing started by a test may ever find real data. Without a folder of its own, a test environment refuses to run.
os.environ["PFM_ENV"] = "test"
os.environ.pop("PFM_HOME", None)
# A shell makes its background jobs ignore Ctrl+C, and programs started by the tests would inherit that.
signal.signal(signal.SIGINT, signal.default_int_handler)
# Spaces, letters of another alphabet and characters with a special meaning, all in one folder name.
DIFFICULT_NAME = "My data דוגמה #1 100% & more"


def files_of_the_user(folder: Path) -> dict[Path, tuple[int, int]] | None:
    """Size and time of every file with real data. None while the user's own application runs, which changes them."""
    if any(folder.glob("run/*.json")):
        return None
    return {file: (file.stat().st_size, file.stat().st_mtime_ns) for file in folder.rglob("*") if file.is_file()}


@pytest.fixture(autouse=True, scope="session")
def real_data_stays_untouched() -> Iterator[None]:
    folder = default_data_folder()
    existed, before = folder.exists(), files_of_the_user(folder)
    yield
    assert folder.exists() == existed, f"a test used the folder for real data: {folder}"
    after = files_of_the_user(folder)
    if before is not None and after is not None:
        assert after == before, "a test changed real data, or you used the application during the tests"


def is_open_here(path: Any) -> bool:
    """Does this process still use the file?"""
    try:
        wanted = Path(path).stat()
    except OSError:
        return False
    for descriptor in Path("/dev/fd").iterdir():
        with contextlib.suppress(OSError):
            found = os.fstat(int(descriptor.name))
            if (found.st_dev, found.st_ino) == (wanted.st_dev, wanted.st_ino):
                return True
    return False


@pytest.fixture(autouse=True)
def open_files_cannot_be_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows refuses to replace or delete a file that is still open. The other systems allow it, so a
    mistake would stay unnoticed there. In the tests, this rule applies everywhere."""
    if sys.platform == "win32":
        return

    def strict(name: str) -> None:
        real = getattr(os, name)

        def checked(*paths: Any, **options: Any) -> None:
            if not any(options.values()):  # with an open folder, the paths are not complete
                for path in paths:
                    if is_open_here(path):
                        raise PermissionError(errno.EACCES, "Windows would refuse this, because the file is open", path)
            real(*paths, **options)

        monkeypatch.setattr(os, name, checked)

    for name in ("unlink", "remove", "rename", "replace"):
        strict(name)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / DIFFICULT_NAME
    folder.mkdir()
    return folder


@pytest.fixture
def settings(home: Path) -> Settings:
    result = Settings(Environment.TEST, home, home, 0)
    result.create_folders()
    return result


def leave_as_after_a_crash(settings: Settings, entries: int = 300) -> Path:
    """The newest entries are only in the side file. Returns that file."""
    side_file = settings.data / "pfm.sqlite3-wal"
    with contextlib.closing(connect_file(settings.database)) as connection:
        connection.execute("PRAGMA wal_autocheckpoint = 0")
        rows = [(f"setting {n}", "1", "2026-01-01T00:00:00Z") for n in range(entries)]
        connection.execute("BEGIN")
        connection.executemany("INSERT INTO app_settings VALUES (?, ?, ?)", rows)
        connection.execute("COMMIT")
        contents = {file: file.read_bytes() for file in (settings.database, side_file)}
    for file, content in contents.items():
        file.write_bytes(content)
    return side_file


@pytest.fixture
def crash() -> Callable[..., Path]:
    return leave_as_after_a_crash


@dataclass
class Answer:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.body)

    @property
    def code(self) -> str:
        return str(self.json["code"])


@dataclass
class RunningApplication:
    """The complete application behind a real socket, in this process."""

    settings: Settings
    database: Database
    keys: Keys
    secret: str
    app: Any
    stopped: list[bool]

    @property
    def host(self) -> str:
        return f"127.0.0.1:{self.settings.port}"

    @property
    def origin(self) -> str:
        return f"http://{self.host}"

    def session(self) -> str:
        key = self.keys.exchange(self.keys.new_one_time_key())
        assert key
        return key

    def ask(self, method: str, path: str, headers: dict[str, str] | None = None, body: Any = None) -> Answer:
        """Send exactly these headers and nothing else that a check could depend on."""
        connection = http.client.HTTPConnection("127.0.0.1", self.settings.port, timeout=10)
        try:
            data = None if body is None else json.dumps(body).encode()
            # In one piece. A refused request is not read to its end, and Windows then drops the answer.
            pieces: list[bytes] = []
            send, connection.send = connection.send, pieces.append
            connection.request(method, path, data, {"Content-Type": "application/json", **(headers or {})})
            send(b"".join(pieces))
            answer = connection.getresponse()
            return Answer(answer.status, {name.lower(): value for name, value in answer.getheaders()}, answer.read())
        finally:
            connection.close()

    def page(self, method: str, path: str, body: Any = None, *, session: str | None = None) -> Answer:
        """Send a request as the application's own page does."""
        headers = {"Origin": self.origin, "Sec-Fetch-Site": "same-origin"}
        if session:
            headers["X-PFM-Session"] = session
        return self.ask(method, path, headers, body)

    def as_page(self) -> Callable[..., Any]:
        """Calls the API like the page does, and expects success or the given status."""
        session = self.session()

        def call(method: str, path: str, body: Any = None, status: int | None = None) -> Any:
            answer = self.page(method, f"/api/{path}", body, session=session)
            expected = status or {"GET": 200, "POST": 201, "PUT": 204, "DELETE": 204}[method]
            assert answer.status == expected, answer.body
            return answer.json if answer.body else None

        return call

    def raw(self, text: str) -> bytes:
        """Send a hand-written request and return the complete answer."""
        with socket.create_connection(("127.0.0.1", self.settings.port), timeout=10) as connection:
            connection.sendall(text.replace("\n", "\r\n").encode("latin-1"))
            parts = []
            while part := connection.recv(65536):
                parts.append(part)
        return b"".join(parts)

    def log_after(self, expected: str) -> str:
        """The log, once it contains this text. The server writes some lines just after it has answered."""
        deadline = time.monotonic() + 5
        while expected not in (text := (self.settings.logs / "pfm.log").read_text(encoding="utf-8")):
            assert time.monotonic() < deadline, f"the log does not contain: {expected}"
            time.sleep(0.01)
        return text


@dataclass
class Launcher:
    """Runs the launcher the way a user does: as a program of its own."""

    command: list[str]
    env: dict[str, str]
    folder: Path = ROOT

    def run(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*self.command, *arguments], cwd=self.folder, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", timeout=240,
        )  # fmt: skip

    def ok(self, *arguments: str) -> str:
        result = self.run(*arguments)
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    def start(self) -> str:
        """Start without a browser and return the address that would have been opened."""
        return self.ok("start", "--no-browser").strip().splitlines()[-1]

    @property
    def settings(self) -> Settings:
        return load_settings(self.env)

    @property
    def state(self) -> dict[str, Any]:
        state: dict[str, Any] = json.loads(self.settings.state_file.read_text(encoding="utf-8"))
        return state


@pytest.fixture
def make_launcher(home: Path) -> Iterator[Callable[..., Launcher]]:
    made = []

    def make(command: Sequence[str] = (), folder: Path = ROOT, **extra: str) -> Launcher:
        env = {**os.environ, "PFM_ENV": "test", "PFM_HOME": str(home), **extra}
        standard = [sys.executable, "-I", "-X", "utf8", str(ROOT / "scripts" / "launcher.py")]
        made.append(Launcher(list(command) or standard, env, folder))
        return made[-1]

    yield make
    for launcher in made:
        if launcher.folder.exists():
            launcher.run("stop")


@pytest.fixture
def launcher(make_launcher: Callable[..., Launcher]) -> Launcher:
    return make_launcher()


@contextlib.contextmanager
def serve(home: Path, environment: Environment = Environment.TEST) -> Iterator[RunningApplication]:
    server_socket = loopback_socket(0)
    settings = Settings(environment, home, home, server_socket.getsockname()[1])
    prepare_database(settings)
    start_logging(settings.logs)
    database, secret, stopped = Database(settings.database), "launcher secret of the tests", []
    keys = Keys(secret)
    activity = Activity()
    when_unused = WhenUnused(activity, database, lambda: stopped.append(True))  # it does not watch in the tests
    context = Context(
        settings, database, Backups(settings, database), keys, "2026-01-01T00:00:00Z",
        lambda: stopped.append(True), activity, when_unused,
    )  # fmt: skip
    app = create_app(context)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, ws="none", lifespan="off", server_header=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [server_socket]})
    thread.start()
    while not server.started:
        time.sleep(0.01)
    try:
        yield RunningApplication(settings, database, keys, secret, app, stopped)
    finally:
        server.should_exit = True
        thread.join()
        server_socket.close()
        database.close()
        log = logging.getLogger()
        for handler in [handler for handler in log.handlers if isinstance(handler, logging.FileHandler)]:
            log.removeHandler(handler)
            handler.close()
        log.setLevel(logging.WARNING)  # as before, for tests that look at what was logged


@pytest.fixture(scope="module")
def application(tmp_path_factory: pytest.TempPathFactory) -> Iterator[RunningApplication]:
    """One for all tests of a file, with an empty household."""
    with serve(tmp_path_factory.mktemp("application") / DIFFICULT_NAME) as running:
        yield running


@pytest.fixture(scope="session")
def new_database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Created once and copied for each test, because creating takes much longer than copying."""
    home = tmp_path_factory.mktemp("new database")
    settings = Settings(Environment.TEST, home, home, 0)
    prepare_database(settings)
    return settings.database


@pytest.fixture
def database(settings: Settings, new_database: Path) -> Iterator[Database]:
    shutil.copyfile(new_database, settings.database)
    result = Database(settings.database)
    yield result
    result.close()


@pytest.fixture
def household(database: Database) -> Iterator[Household]:
    """After every test that uses it, the database must pass all checks."""
    result = Household(database)
    yield result
    assert result.problems() == []


@pytest.fixture
def running_household(household: Household) -> Iterator[RunningApplication]:
    """The application, opened with the data of `household`."""
    with serve(household.database.path.parent) as running:
        yield running
