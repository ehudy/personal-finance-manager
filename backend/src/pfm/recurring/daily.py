"""Looks every day what has fallen due. Also at the start, because the computer was perhaps off for a long time."""

import logging
import threading
from datetime import date

from pfm.db.connection import Database
from pfm.recurring.schedules import process

log = logging.getLogger("pfm.recurring")

_PAUSE = 30  # seconds between two looks at the calendar


def process_today(database: Database) -> None:
    """It never stops the application: what was not possible now is tried again later, and the user sees it."""
    today = date.today()  # noqa: DTZ011 - the day of this computer
    try:
        with database.write() as session:
            entered = process(session, today)
    except Exception:
        log.exception("the recurring transactions were not processed")
        return
    if entered:
        log.info("%d recurring transactions were entered", entered)


class EveryDay:
    """While the application is open over midnight, or on a computer that was asleep."""

    def __init__(self, database: Database) -> None:
        self._database = database
        self._end = threading.Event()
        self._thread = threading.Thread(target=self._watch, name="recurring", daemon=True)

    def start(self) -> None:
        self._day = date.today()  # noqa: DTZ011
        process_today(self._database)
        self._thread.start()

    def stop(self) -> None:
        self._end.set()
        self._thread.join(timeout=10)

    def _watch(self) -> None:
        while not self._end.wait(_PAUSE):
            if (today := date.today()) != self._day:  # noqa: DTZ011
                self._day = today
                process_today(self._database)
