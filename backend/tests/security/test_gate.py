"""Who may talk to the server. Every rule of docs/SECURITY.md, sections 3 and 4."""

import socket
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts

from pfm.api.app import build_api
from pfm.db.migrate import newest_revision
from pfm.security.gate import (
    FILES,
    LARGEST_BODY,
    LARGEST_FILE_BODY,
    LARGEST_QUICKEN_BODY,
    QUICKEN,
    SECURITY_HEADERS,
)
from pfm.security.keys import MAXIMUM_SESSIONS, ONE_TIME_KEY_SECONDS, Keys


def api_routes() -> list[tuple[str, str]]:
    routes = [
        (method, route.path or "")
        for route in iter_route_contexts(build_api().routes)
        for method in sorted(route.methods or ())
    ]
    # If a new version of FastAPI lists its routes differently, the tests below must not become empty.
    assert ("GET", "/api/status") in routes
    assert len(routes) >= 5
    return routes


EVERY_ROUTE = api_routes()
OTHER_HOSTS = [
    "localhost:{port}", "127.0.0.1", "127.0.0.1:1", "example.com", "example.com:{port}", "127.0.0.1.example.com:{port}",
    "[::1]:{port}", "0.0.0.0:{port}", "127.0.0.1:{port}.", "127.0.0.1:0{port}", "user@127.0.0.1:{port}", "",
]  # fmt: skip


@pytest.mark.parametrize("host", OTHER_HOSTS)
@pytest.mark.parametrize("path", ["/", "/api/status", "/api/session", "/api/launcher/health", "/assets/x.js"])
def test_only_the_exact_address_is_accepted(application, host: str, path: str) -> None:
    headers = {
        "Host": host.format(port=application.settings.port),
        "X-PFM-Session": application.session(),
        "X-PFM-Launcher": application.secret,
    }
    answer = application.ask("GET", path, headers)
    assert (answer.status, answer.code) == (421, "wrong_host")


def test_a_missing_or_repeated_host_is_refused(application) -> None:
    assert b" 421 " in application.raw("GET / HTTP/1.0\n\n").splitlines()[0]
    host = f"Host: {application.host}\n"
    twice = application.raw(f"GET / HTTP/1.1\n{host}Host: example.com\n\n").splitlines()[0]
    assert b" 421 " in twice or b" 400 " in twice


@pytest.mark.parametrize(("method", "path"), EVERY_ROUTE)
def test_every_address_needs_a_key(application, method: str, path: str) -> None:
    if (method, path) == ("POST", "/api/session"):
        answer = application.page(method, path, {"key": "x" * 43})
        assert (answer.status, answer.code) == (401, "key_expired")
        return
    expected = (403, "launcher_only") if "/launcher/" in path else (401, "no_session")
    for headers in ({}, {"X-PFM-Session": "wrong"}, {"X-PFM-Launcher": "wrong"}, {"X-PFM-Session": ""}):
        answer = application.ask(method, path, {"Origin": application.origin, **headers})
        assert (answer.status, answer.code) == expected
    assert application.stopped == []


def test_the_two_kinds_of_key_do_not_open_each_others_doors(application) -> None:
    session, one_time = application.session(), application.keys.new_one_time_key()
    for wrong in (application.secret, one_time):
        assert application.page("GET", "/api/status", session=wrong).status == 401
    for wrong in (session, one_time):
        assert application.ask("GET", "/api/launcher/health", {"X-PFM-Launcher": wrong}).status == 403


@pytest.mark.parametrize(("method", "path"), EVERY_ROUTE)
@pytest.mark.parametrize(
    "extra",
    [
        {"Origin": "https://example.com"},
        {"Origin": "null"},
        {"Origin": "http://localhost:{port}"},
        {"Origin": "https://127.0.0.1:{port}"},
        {"Origin": "http://127.0.0.1:1"},
        {"Origin": "http://127.0.0.1:{port}", "Sec-Fetch-Site": "cross-site"},
        {"Origin": "http://127.0.0.1:{port}", "Sec-Fetch-Site": "same-site"},
        {"Origin": "http://127.0.0.1:{port}", "Sec-Fetch-Site": "none"},
    ],
)
def test_other_websites_are_refused_even_with_a_valid_key(
    application, method: str, path: str, extra: dict[str, str]
) -> None:
    headers = {name: value.format(port=application.settings.port) for name, value in extra.items()}
    keys = {"X-PFM-Session": application.session(), "X-PFM-Launcher": application.secret}
    answer = application.ask(method, path, headers | keys, {"key": application.keys.new_one_time_key()})
    assert answer.status == 403
    assert "access-control-allow-origin" not in answer.headers
    assert application.stopped == []


def test_a_change_without_an_origin_is_refused(application) -> None:
    answer = application.ask("POST", "/api/session", {}, {"key": application.keys.new_one_time_key()})
    assert (answer.status, answer.code) == (403, "origin_missing")


def test_a_question_before_a_foreign_request_gives_no_permission(application) -> None:
    answer = application.ask(
        "OPTIONS", "/api/status", {"Origin": "https://example.com", "Access-Control-Request-Method": "GET"}
    )
    assert answer.status == 403
    assert not [name for name in answer.headers if name.startswith("access-control")]


def test_the_way_in(application) -> None:
    key = application.ask("POST", "/api/launcher/key", {"X-PFM-Launcher": application.secret}).json["key"]
    first = application.page("POST", "/api/session", {"key": key})
    assert first.status == 200
    status = application.page("GET", "/api/status", session=first.json["session"])
    assert (status.status, status.json["environment"]) == (200, "test")
    assert status.json["database"]["revision"] == newest_revision()
    second = application.page("POST", "/api/session", {"key": key})
    assert (second.status, second.code) == (401, "key_expired")


def test_a_one_time_key_expires() -> None:
    now = [0.0]
    keys = Keys("secret", clock=lambda: now[0])
    early, late = keys.new_one_time_key(), keys.new_one_time_key()
    now[0] = ONE_TIME_KEY_SECONDS - 0.1
    session = keys.exchange(early)
    assert session
    assert keys.is_session(session)
    now[0] = ONE_TIME_KEY_SECONDS
    assert keys.exchange(late) is None
    assert keys.is_session(session)


def test_the_oldest_of_many_sessions_ends() -> None:
    keys = Keys("secret")
    sessions = [keys.exchange(keys.new_one_time_key()) or "" for _ in range(MAXIMUM_SESSIONS + 1)]
    assert len(set(sessions)) == MAXIMUM_SESSIONS + 1
    assert [keys.is_session(session) for session in sessions] == [False] + [True] * MAXIMUM_SESSIONS


def test_only_the_launcher_can_stop_the_server(application) -> None:
    assert application.page("POST", "/api/launcher/stop", session=application.session()).status == 403
    assert application.stopped == []
    assert application.ask("POST", "/api/launcher/stop", {"X-PFM-Launcher": application.secret}).status == 200
    assert application.stopped.pop() is True


@pytest.mark.parametrize(
    ("header", "status"),
    [
        (f"Content-Length: {LARGEST_BODY + 1}", 413),
        ("Transfer-Encoding: chunked", 411),
        ("Content-Length: -5", 400),
        ("Content-Length: abc", 400),
    ],
)
def test_unclear_and_large_requests_are_refused_before_reading_them(application, header: str, status: int) -> None:
    lines = f"POST /api/session HTTP/1.1\nHost: {application.host}\nOrigin: {application.origin}\n{header}\n\n"
    assert int(application.raw(lines).split()[1]) == status


@pytest.mark.parametrize(
    ("path", "length", "status"),
    [
        (f"{FILES}preview", LARGEST_FILE_BODY + 1, 413),
        (f"{FILES}preview", LARGEST_FILE_BODY, 401),  # only the key is missing
        (f"{FILES}preview/../../transactions", LARGEST_BODY + 1, 401),
        (f"{QUICKEN}preview", LARGEST_QUICKEN_BODY + 1, 413),
        (f"{QUICKEN}preview", LARGEST_QUICKEN_BODY, 401),
        ("/api/transactions", LARGEST_BODY + 1, 413),
    ],
)
def test_only_the_files_of_a_bank_may_be_larger(application, path: str, length: int, status: int) -> None:
    """A path with dots stays below the addresses for files. The server does not resolve it to another address."""
    lines = (
        f"POST {path} HTTP/1.1\nHost: {application.host}\nOrigin: {application.origin}\nContent-Length: {length}\n\n"
    )
    assert int(application.raw(lines).split()[1]) == status


def test_a_path_with_dots_does_not_reach_another_address(application) -> None:
    session = application.session()
    assert application.page("POST", f"{FILES}preview/../../transactions", session=session).status == 404


def test_websockets_are_refused(application) -> None:
    answer = application.raw(
        f"GET /api/status HTTP/1.1\nHost: {application.host}\nConnection: Upgrade\nUpgrade: websocket\n"
        "Sec-WebSocket-Version: 13\nSec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==\n\n"
    )
    assert b" 401 " in answer.splitlines()[0]


@pytest.mark.parametrize(
    "path",
    [
        "/../pyproject.toml", "/..%2f..%2fpyproject.toml", "/%2e%2e/app.py", "/assets/../../api/app.py", "/version.py",
        "/assets/..%2f..%2fversion.py", "//etc/passwd", "/C:/Windows/win.ini", "/..\\..\\version.py", "/.env",
    ],
)  # fmt: skip
def test_no_other_file_can_be_read(application, path: str) -> None:
    line, _, rest = application.raw(f"GET {path} HTTP/1.1\nHost: {application.host}\nConnection: close\n\n").partition(
        b"\r\n"
    )
    assert b" 404 " in line or b"text/html" in rest
    assert b"VERSION" not in rest
    assert b"[project]" not in rest
    assert b"root:" not in rest


def test_protective_headers_are_on_every_answer(application) -> None:
    answers = [
        application.ask("GET", "/"),
        application.ask("GET", "/missing.js"),
        application.ask("GET", "/", {"Host": "example.com"}),
        application.ask("DELETE", "/"),
        application.ask("GET", "/api/status"),
        application.page("GET", "/api/status", session=application.session()),
        application.page("GET", "/api/missing", session=application.session()),
        application.page("POST", "/api/session", {"key": 5}),
    ]
    assert {answer.status for answer in answers} >= {200, 401, 404, 405, 421, 422}
    for answer in answers:
        assert {name: answer.headers.get(name) for name in SECURITY_HEADERS} == SECURITY_HEADERS
        assert answer.headers["cache-control"] == "no-store"
        assert "server" not in answer.headers
        assert "set-cookie" not in answer.headers


def test_scripts_cannot_be_smuggled_into_the_page() -> None:
    policy = SECURITY_HEADERS["content-security-policy"]
    assert "unsafe" not in policy
    assert "http" not in policy
    assert "default-src 'none'" in policy


def test_the_log_contains_no_keys_and_no_values(application) -> None:
    session, one_time = application.session(), application.keys.new_one_time_key()
    application.page("GET", "/api/status?note=fictional-payee", session=session)
    application.page("POST", "/api/session", {"key": one_time})
    application.page("POST", "/api/session", {"key": ["fictional-amount"]})
    application.page("GET", "/api/status", session="fictional-wrong-key")
    application.page("GET", "/api/marks-the-end", session=session)
    log = application.log_after("GET /api/marks-the-end 404")
    assert "POST /api/session 200" in log
    assert "GET /api/status 200" not in log
    assert "invalid request" in log
    assert "refused no_session" in log
    for secret in (session, one_time, application.secret, "fictional"):
        assert secret not in log


def test_an_unexpected_error_is_logged_without_its_text(application) -> None:
    inner = application.app.app

    @inner.get("/api/test-only")
    def broken() -> None:
        # Put together while running, because the log may show the lines of the source code.
        try:
            raise ValueError("-".join(["fictional", "payee"]))
        except ValueError as error:
            raise RuntimeError("-".join(["fictional", "account"])) from error

    inner.router.routes.insert(0, inner.router.routes.pop())
    try:
        answer = application.page("GET", "/api/test-only", session=application.session())
    finally:
        inner.router.routes.pop(0)
    assert (answer.status, answer.code) == (500, "internal_error")
    assert "fictional" not in answer.body.decode()
    log = application.log_after("GET /api/test-only 500")
    assert log.count("builtins.RuntimeError") == 1
    assert "builtins.ValueError" in log
    assert "in broken" in log
    assert "fictional-payee" not in log
    assert "fictional-account" not in log


def own_network_addresses() -> list[str]:
    """This computer's addresses in its network. Nothing is sent: UDP only chooses a route."""
    found = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # an address reserved for documentation
            found.add(probe.getsockname()[0])
        except OSError:
            pass
    return [address for address in found if not address.startswith("127.")]


def test_the_network_address_does_not_answer(application) -> None:
    addresses = own_network_addresses()
    if not addresses:
        pytest.skip("this computer has no network connection now")
    for address in addresses:
        with pytest.raises(OSError), socket.create_connection((address, application.settings.port), timeout=2):
            pass


def test_there_is_no_way_to_listen_elsewhere() -> None:
    source = Path(__file__).parents[2] / "src" / "pfm"
    for file in source.rglob("*.py"):
        text = file.read_text(encoding="utf-8")
        assert "0.0.0.0" not in text  # noqa: S104
        assert "host=" not in text
