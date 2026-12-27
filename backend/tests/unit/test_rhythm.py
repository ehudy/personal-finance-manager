"""On which days something comes again. The expected days are written out by hand."""

from datetime import date, timedelta

import pytest

from pfm.recurring.rhythm import Rhythm


def days(rhythm: Rhythm, count: int) -> list[str]:
    return [
        f"{day:%d/%m/%y}" for day, _ in zip(rhythm.after(rhythm.start - timedelta(days=1)), range(count), strict=False)
    ]


@pytest.mark.parametrize(
    ("start", "unit", "interval", "expected"),
    [
        ((2026, 1, 31), "month", 1, ["31/01/26", "28/02/26", "31/03/26", "30/04/26", "31/05/26"]),
        ((2027, 12, 31), "month", 2, ["31/12/27", "29/02/28", "30/04/28", "30/06/28", "31/08/28"]),
        ((2026, 1, 15), "month", 3, ["15/01/26", "15/04/26", "15/07/26", "15/10/26", "15/01/27"]),
        ((2024, 2, 29), "year", 1, ["29/02/24", "28/02/25", "28/02/26", "28/02/27", "29/02/28"]),
        ((2026, 12, 30), "day", 1, ["30/12/26", "31/12/26", "01/01/27", "02/01/27", "03/01/27"]),
        ((2026, 12, 24), "week", 2, ["24/12/26", "07/01/27", "21/01/27", "04/02/27", "18/02/27"]),
    ],
)
def test_the_days(start: tuple[int, int, int], unit: str, interval: int, expected: list[str]) -> None:
    assert days(Rhythm(date(*start), unit, interval), 5) == expected  # type: ignore[arg-type]


def test_the_end() -> None:
    start = date(2026, 1, 31)
    assert days(Rhythm(start, "month", 1, end=date(2026, 3, 30)), 9) == ["31/01/26", "28/02/26"]
    assert days(Rhythm(start, "month", 1, end=date(2026, 3, 31)), 9) == ["31/01/26", "28/02/26", "31/03/26"]
    assert days(Rhythm(start, "month", 1, times=2), 9) == ["31/01/26", "28/02/26"]
    assert days(Rhythm(date(2199, 11, 30), "month", 1), 9) == ["30/11/99", "30/12/99"]
    assert days(Rhythm(date(2199, 12, 30), "day", 1), 9) == ["30/12/99", "31/12/99"]


@pytest.mark.parametrize("unit", ["day", "week", "month", "year"])
@pytest.mark.parametrize("interval", [1, 2, 5])
def test_looking_from_any_day_finds_the_same_days(unit: str, interval: int) -> None:
    rhythm = Rhythm(date(2023, 12, 31), unit, interval)  # type: ignore[arg-type]
    until = date(2029, 1, 1)
    everything = list(rhythm.between(date(2023, 1, 1), until))
    for ahead in range(0, 1800, 7):
        after = date(2023, 12, 1) + timedelta(days=ahead)
        assert list(rhythm.between(after, until)) == [day for day in everything if day > after]
    assert [day for day in everything if rhythm.contains(day)] == everything
    assert not rhythm.contains(date(2023, 12, 30))
