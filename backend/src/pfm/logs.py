"""Local diagnostic logs, limited in size and without personal data."""

import logging
import logging.handlers
import time
import traceback
from pathlib import Path


class _Formatter(logging.Formatter):
    """Writes where an error happened and its type, but not its text, which could contain an amount or a name."""

    converter = staticmethod(time.gmtime)

    def formatException(self, ei: object) -> str:
        error = ei[1] if isinstance(ei, tuple) else None
        lines: list[str] = []
        while isinstance(error, BaseException):
            lines += [line.rstrip() for line in traceback.format_tb(error.__traceback__)]
            lines.append(f"{type(error).__module__}.{type(error).__qualname__}")
            error = error.__cause__ or error.__context__
        return "\n".join(lines)


def start_logging(folder: Path) -> None:
    handler = logging.handlers.RotatingFileHandler(
        folder / "pfm.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(_Formatter("%(asctime)sZ %(levelname)s %(name)s: %(message)s", "%Y-%m-%dT%H:%M:%S"))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    for name in ("sqlalchemy", "uvicorn.access", "asyncio"):
        logging.getLogger(name).setLevel(logging.WARNING)
