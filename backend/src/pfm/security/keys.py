"""One-time keys and session keys. They exist only in memory and end with the server."""

import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Callable

ONE_TIME_KEY_SECONDS = 120
MAXIMUM_SESSIONS = 50


def _digest(key: str) -> bytes:
    return hashlib.sha256(key.encode("utf-8", "surrogatepass")).digest()


class Keys:
    def __init__(self, launcher_secret: str, clock: Callable[[], float] = time.monotonic) -> None:
        self._launcher = _digest(launcher_secret)
        self._clock = clock
        self._lock = threading.Lock()
        self._one_time: dict[bytes, float] = {}
        self._sessions: dict[bytes, None] = {}

    def is_launcher(self, secret: str) -> bool:
        return hmac.compare_digest(_digest(secret), self._launcher)

    def new_one_time_key(self) -> str:
        key = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._one_time = {known: end for known, end in self._one_time.items() if end > now}
            self._one_time[_digest(key)] = now + ONE_TIME_KEY_SECONDS
        return key

    def exchange(self, one_time_key: str) -> str | None:
        """Turn a one-time key into a session key. The one-time key is used up in any case."""
        with self._lock:
            end = self._one_time.pop(_digest(one_time_key), 0.0)
            if end <= self._clock():
                return None
            session = secrets.token_urlsafe(32)
            self._sessions[_digest(session)] = None
            while len(self._sessions) > MAXIMUM_SESSIONS:
                self._sessions.pop(next(iter(self._sessions)))
            return session

    def is_session(self, key: str) -> bool:
        # Only digests are compared, so timing says nothing about a real key.
        with self._lock:
            return _digest(key) in self._sessions

    def end_all_sessions(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._one_time.clear()
