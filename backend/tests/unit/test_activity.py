"""When the application stops by itself, and what keeps it running."""

import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from pfm import activity as module
from pfm.activity import SHORTER, Activity, WhenUnused, shorter_limit
from pfm.config import Environment, Settings
from pfm.db.connection import Database
from pfm.preferences import save_preferences


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def watching(
    clock: Clock, database: Database, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[Activity, WhenUnused, list[bool]]]:
    """It looks every few milliseconds, and its clock moves only when the test says so."""
    monkeypatch.setattr(module, "_PAUSE", 0.005)
    activity, stopped = Activity(clock), []
    watcher = WhenUnused(activity, database, lambda: stopped.append(True))
    watcher.start()
    yield activity, watcher, stopped
    watcher.end()


def pass_time(clock: Clock, activity: Activity, seconds: float) -> None:
    """In small steps, because a jump means that the computer was asleep."""
    end = clock.now + seconds
    while clock.now < end:
        clock.now = min(end, clock.now + 0.04)
        activity.look()


def settles(condition: Callable[[], bool]) -> bool:
    deadline = time.monotonic() + 2
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.005)
    return condition()


def test_it_stops_after_twenty_minutes_unless_the_user_wants_something_else(watching, clock, database) -> None:
    activity, watcher, stopped = watching
    assert watcher.seconds_left() == 20 * 60
    pass_time(clock, activity, 19 * 60)
    assert watcher.seconds_left() == 60
    activity.touch()
    assert watcher.seconds_left() == 20 * 60
    pass_time(clock, activity, 11 * 60)
    time.sleep(0.05)
    assert stopped == []
    with database.write() as session:
        save_preferences(session, stop_after_minutes=10)
    assert settles(lambda: stopped == [True])


def test_never_is_never(watching, clock, database) -> None:
    activity, watcher, stopped = watching
    with database.write() as session:
        save_preferences(session, stop_after_minutes=0)
    pass_time(clock, activity, 5000)
    time.sleep(0.05)
    assert (watcher.seconds_left(), stopped) == (None, [])


def test_what_is_running_is_never_interrupted(watching, clock, database) -> None:
    activity, _, stopped = watching
    with activity.request(is_use=True):  # an import, for example
        pass_time(clock, activity, 1300)
        time.sleep(0.05)
        assert stopped == []
    pass_time(clock, activity, 1100)
    time.sleep(0.05)
    assert stopped == [], "after the import, the time begins again"
    with database.write():  # something in the background, such as recurring transactions
        pass_time(clock, activity, 200)
        time.sleep(0.05)
        assert stopped == []
    assert settles(lambda: stopped == [True])


def test_reading_alone_does_not_keep_it_running(clock: Clock) -> None:
    activity = Activity(clock)
    clock.now += 50
    with activity.request(is_use=False):
        assert activity.is_busy
    assert (activity.is_busy, activity.unused()) == (False, 50)
    with activity.request(is_use=True):
        clock.now += 30
    assert activity.unused() == 0


def test_the_time_in_which_the_computer_sleeps_does_not_count(clock: Clock) -> None:
    activity = Activity(clock)
    clock.now += 5
    activity.look()
    clock.now += 8 * 3600
    activity.look()
    assert activity.unused() == 5


def test_a_shorter_time_is_only_for_trying_it(tmp_path: Path) -> None:
    def limit(environment: Environment, text: str) -> int | None:
        return shorter_limit(Settings(environment, tmp_path, tmp_path, 0), {SHORTER: text} if text else {})

    assert limit(Environment.DEMO, "90") == 90
    assert limit(Environment.DEVELOPMENT, "0") == 0
    assert limit(Environment.DEMO, "") is None
    assert limit(Environment.DEMO, "soon") is None
    assert limit(Environment.PRODUCTION, "90") is None


def test_what_begins_while_it_looks_is_not_interrupted(
    clock: Clock, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading the limit takes a moment, in which something can begin in the background."""
    watcher = WhenUnused(Activity(clock), database, lambda: None)
    read_limit, writing = watcher.limit, database.write()

    def limit() -> int:
        result = read_limit()
        writing.__enter__()
        clock.now += 1300
        return result

    monkeypatch.setattr(watcher, "limit", limit)
    try:
        assert watcher._is_over() is False
    finally:
        writing.__exit__(None, None, None)
