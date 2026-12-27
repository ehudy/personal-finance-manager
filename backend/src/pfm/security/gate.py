"""The gate in front of every request.

Everything is refused unless a rule here allows it. New API addresses are therefore protected
without anyone having to remember it.
"""

import json
import logging
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from pfm.activity import Activity
from pfm.errors import Problem
from pfm.security.keys import Keys

log = logging.getLogger("pfm.requests")

SESSION_HEADER = "x-pfm-session"
LAUNCHER_HEADER = "x-pfm-launcher"
READING = {"GET", "HEAD"}  # pages also do this by themselves, so it does not show that somebody is there
EXCHANGE = ("POST", "/api/session")
ACTIVITY = "/api/activity"
LARGEST_BODY = 1_000_000
# The files of a bank are sent as text inside JSON, which makes them a third larger.
FILES = "/api/statement-files/"
LARGEST_FILE_BODY = 8_000_000
QUICKEN = "/api/quicken/"
LARGEST_QUICKEN_BODY = 28_000_000
SECURITY_HEADERS = {
    "content-security-policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self';"
        " connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "cross-origin-embedder-policy": "require-corp",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=(), geolocation=(), microphone=(), payment=(), usb=()",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
}


class Gate:
    def __init__(self, app: ASGIApp, *, port: int, keys: Keys, activity: Activity) -> None:
        self.app = app
        self.keys = keys
        self.activity = activity
        self.host = f"127.0.0.1:{port}"
        self.origin = f"http://{self.host}"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            raise RuntimeError("only ordinary requests are supported")
        started = time.perf_counter()
        status = 0

        async def send_protected(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = {name.decode("latin-1").lower(): value for name, value in message["headers"]}
                headers |= {name: value.encode() for name, value in SECURITY_HEADERS.items()}
                headers.setdefault("cache-control", b"no-store")
                message = {**message, "headers": [(name.encode(), value) for name, value in headers.items()]}
            await send(message)

        try:
            self._check(scope)
        except Problem as problem:
            log.warning("refused %s", problem.code)
            # The body of the request was not read, so the connection cannot be used again.
            await self._answer(problem, send_protected, close=True)
            return
        try:
            with self.activity.request(is_use=scope["method"] not in READING):
                await self.app(scope, receive, send_protected)
        except Exception:
            log.exception("unexpected error")
            if not status:
                await self._answer(Problem("internal_error", "Something went wrong.", status=500), send_protected)
        milliseconds = (time.perf_counter() - started) * 1000
        path = scope["raw_path"].decode("ascii", "replace")
        # Ordinary reading is not worth a line. It would push the important entries out of the log.
        if (scope["method"] not in READING and path != ACTIVITY) or status >= 400 or milliseconds > 1000:
            log.info("%s %s %d %.0f ms", scope["method"], path, status, milliseconds)

    def _check(self, scope: Scope) -> None:
        headers: dict[str, list[str]] = {}
        for name, value in scope["headers"]:
            headers.setdefault(name.decode("latin-1").lower(), []).append(value.decode("latin-1"))

        if headers.get("host") != [self.host]:
            raise Problem("wrong_host", "This address is not accepted.", f"Use {self.origin}", status=421)
        if "transfer-encoding" in headers:
            raise Problem("length_required", "The size of the request is missing.", status=411)
        length = headers.get("content-length", ["0"])
        limits = {FILES: LARGEST_FILE_BODY, QUICKEN: LARGEST_QUICKEN_BODY}
        largest = next((limit for start, limit in limits.items() if scope["path"].startswith(start)), LARGEST_BODY)
        if len(length) != 1 or not length[0].isdecimal() or int(length[0]) > largest:
            raise Problem("too_large", "The request is too large.", status=413)

        method, path = scope["method"], scope["path"]
        if not path.startswith("/api"):
            if method not in READING:
                raise Problem("not_allowed", "This is not possible here.", status=405)
            return

        origins = headers.get("origin", [])
        sites = headers.get("sec-fetch-site", [])
        if path.startswith("/api/launcher/"):
            # The launcher is not a browser. A request that comes from any web page is refused.
            if origins or sites or not self.keys.is_launcher(self._one(headers, LAUNCHER_HEADER)):
                raise Problem("launcher_only", "Only the launcher may do this.", status=403)
            return
        if any(site != "same-origin" for site in sites) or any(origin != self.origin for origin in origins):
            raise Problem("foreign_origin", "Requests from other websites are refused.", status=403)
        if method not in READING and not origins:
            raise Problem("origin_missing", "The origin of the request is missing.", status=403)
        if (method, path) == EXCHANGE:
            return
        if not self.keys.is_session(self._one(headers, SESSION_HEADER)):
            raise Problem(
                "no_session", "This page is not connected.", "Open the application from its shortcut.", status=401
            )

    @staticmethod
    def _one(headers: dict[str, list[str]], name: str) -> str:
        values = headers.get(name, [])
        return values[0] if len(values) == 1 else ""

    @staticmethod
    async def _answer(problem: Problem, send: Send, *, close: bool = False) -> None:
        body = json.dumps(problem.answer()).encode()
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        if close:
            headers.append((b"connection", b"close"))
        await send({"type": "http.response.start", "status": problem.status, "headers": headers})
        await send({"type": "http.response.body", "body": body})
