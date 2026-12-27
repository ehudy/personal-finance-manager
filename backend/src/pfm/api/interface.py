"""Serves the finished interface, which the build puts into pfm/web."""

from pathlib import Path

from starlette.responses import HTMLResponse, Response
from starlette.types import Receive, Scope, Send

from pfm.errors import Problem

WEB = Path(__file__).parents[1] / "web"
# Stated here because Python would ask Windows, where another program may have changed the answer.
# A script with a wrong type is not run, and the page would stay empty.
TYPES = {
    ".css": "text/css",
    ".html": "text/html",
    ".ico": "image/x-icon",
    ".js": "text/javascript",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}
_NOT_BUILT = (
    "<!doctype html><html lang=en><meta charset=utf-8><title>Interface missing</title>"
    "<h1>The interface has not been built</h1>"
    "<p>This is a copy of the source code. Run the setup, or build the interface as described in DEVELOPMENT.md.</p>"
)


class Interface:
    """Offers exactly the files that existed at the start. Every other address opens the page itself.

    They are kept in memory (about 1 MB), so that an open page still works after a newer version was built.
    """

    def __init__(self, folder: Path = WEB) -> None:
        files = [file for file in folder.rglob("*") if file.suffix in TYPES] if folder.exists() else []
        self.files = {file.relative_to(folder).as_posix(): (TYPES[file.suffix], file.read_bytes()) for file in files}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._answer(scope["path"].lstrip("/"))(scope, receive, send)

    def _answer(self, path: str) -> Response:
        file = self.files.get(path)
        if file is None and ("." in path or path.startswith("api")):
            raise Problem("not_found", "This address does not exist.", status=404)
        file = file or self.files.get("index.html")
        if file is None:
            return HTMLResponse(_NOT_BUILT, status_code=503)
        # Names in this folder contain a checksum of the content, so the browser may keep these files.
        keep = {"cache-control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None
        media_type, content = file
        return Response(content, media_type=media_type, headers=keep)
