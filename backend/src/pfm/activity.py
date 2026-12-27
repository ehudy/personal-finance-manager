"""Whether somebody uses the application. If nobody does for a while, it stops by itself (decision A107).

What counts is what a person does: the pages report the keyboard and the mouse, and every change counts as well. What
pages ask for by themselves does not. While a request is answered or the database is in use, nothing is stopped.
"""

import logging
import os
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager

from pfm.config import Environment, Settings
from pfm.db.connection import Database
from pfm.preferences import read_preferences

log = logging.getLogger("pfm.activity")

_PAUSE = 2.0  # seconds between two looks
# A shorter time, to try it without waiting. 0 is never. The version with real data ignores it.
SHORTER = "PFM_STOP_AFTER_SECONDS"


class Activity:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._last_use = self._last_look = clock()
        self._requests = 0

    def touch(self) -> None:
        """Somebody is there."""
        with self._lock:
            self._last_use = self._clock()

    @contextmanager
    def request(self, *, is_use: bool) -> Iterator[None]:
        """While a request is answered. A long one counts until its end, so an import is followed by the full time."""
        with self._lock:
            self._requests += 1
        if is_use:
            self.touch()
        try:
            yield
        finally:
            if is_use:
                self.touch()
            with self._lock:
                self._requests -= 1

    @property
    def is_busy(self) -> bool:
        with self._lock:
            return self._requests > 0

    def unused(self) -> float:
        """The seconds since somebody was there."""
        with self._lock:
            return max(0.0, self._clock() - self._last_use)

    def look(self) -> None:
        """Called regularly. After a long gap, the computer was asleep, and this time does not count."""
        with self._lock:
            now = self._clock()
            gap = now - self._last_look
            if gap > 10 * _PAUSE:
                self._last_use += gap
            self._last_look = now


def shorter_limit(settings: Settings, env: Mapping[str, str] = os.environ) -> int | None:
    text = env.get(SHORTER, "")
    return int(text) if text.isdecimal() and settings.environment is not Environment.PRODUCTION else None


class WhenUnused:
    """Stops the application when nobody has used it for as long as the settings say."""

    def __init__(
        self, activity: Activity, database: Database, stop: Callable[[], None], shorter: int | None = None
    ) -> None:
        self._activity, self._database, self._stop, self._shorter = activity, database, stop, shorter
        self._end = threading.Event()
        self._thread = threading.Thread(target=self._watch, name="unused", daemon=True)

    def limit(self) -> int:
        """In seconds. 0 is never."""
        if self._shorter is not None:
            return self._shorter
        with self._database.read() as session:
            return read_preferences(session).stop_after_minutes * 60

    def seconds_left(self) -> int | None:
        """Until it stops, if nobody does anything. None if it never does."""
        limit = self.limit()
        return max(0, round(limit - self._activity.unused())) if limit else None

    def start(self) -> None:
        self._thread.start()

    def end(self) -> None:
        self._end.set()
        if self._thread.is_alive():
            self._thread.join(timeout=10)

    def _watch(self) -> None:
        while not self._end.wait(_PAUSE):
            self._activity.look()
            try:
                if self._is_over():
                    log.info("nobody uses the application, so it stops")
                    self._stop()
                    return
            except Exception:  # for example, the data is just being replaced. It is asked again soon.
                log.warning("it is not known whether the application is used", exc_info=True)

    def _is_over(self) -> bool:
        limit = self.limit()
        if not limit or self._activity.unused() < limit:
            return False
        # Looked at last, because something can begin while the limit is read.
        if self._activity.is_busy or self._database.is_in_use:
            return False
        return self._activity.unused() >= limit  # somebody may have come back in this moment
