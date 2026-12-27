"""What the routes need, created once when the server starts."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, Request

from pfm.activity import Activity, WhenUnused
from pfm.backup.service import Backups
from pfm.config import Settings
from pfm.db.connection import Database
from pfm.security import Keys


@dataclass(frozen=True)
class Context:
    settings: Settings
    database: Database
    backups: Backups
    keys: Keys
    started_at: str
    stop: Callable[[], None]
    activity: Activity
    when_unused: WhenUnused


def _context(request: Request) -> Context:
    return cast(Context, request.app.state.context)


InContext = Annotated[Context, Depends(_context)]
