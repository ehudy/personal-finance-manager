"""Values that arrive as JSON are clean after validation, and mistakes of the interface are refused."""

from datetime import date

import pytest
from pydantic import TypeAdapter, ValidationError

from pfm.errors import Problem, problem_from
from pfm.fields import CalendarDate, LongText, MoneyText, ShortText, to_minor, to_text

money, day = TypeAdapter(MoneyText), TypeAdapter(CalendarDate)
short, long = TypeAdapter(ShortText), TypeAdapter(LongText)


def test_an_amount_has_one_form() -> None:
    assert [money.validate_python(text) for text in ("5", "-5.5", "0005.00", "-0")] == ["5.00", "-5.50", "5.00", "0.00"]
    assert (to_minor("-1234.50"), to_text(-123450)) == (-123450, "-1234.50")


@pytest.mark.parametrize("wrong", [5, 5.0, "", " 5", "5,000.00", "1.001", "+5", "٥", None, True])
def test_other_amounts_are_refused(wrong: object) -> None:
    with pytest.raises(ValidationError):
        money.validate_python(wrong)


def test_dates() -> None:
    assert day.validate_python("2024-02-29") == date(2024, 2, 29)
    assert day.dump_json(date(2026, 1, 5)) == b'"2026-01-05"'
    for wrong in ("2023-02-29", "2026-1-5", "20260105", "05/01/2026", 0, None, "1899-12-31", "2200-01-01"):
        with pytest.raises(ValidationError):
            day.validate_python(wrong)


def test_optional_texts() -> None:
    assert [short.validate_python(text) for text in (None, "", "  ", " a \n b ")] == [None, None, None, "a b"]
    assert long.validate_python("  first   line \r\n\r\nsecond\u200e line\n\n") == "first line\n\nsecond line"
    assert long.validate_python(" \n ") is None


def test_the_launcher_receives_only_what_version_0_1_0_understands() -> None:
    """It calls Problem(**report). One more name would make an old launcher fail during an update."""
    problem = Problem("code", "Title.", "Advice.", status=409, details=["one"], field="name")
    assert problem.as_dict() == {"code": "code", "title": "Title.", "advice": "Advice."}
    assert problem.answer() == problem.as_dict() | {"details": ["one"], "field": "name", "confirmation": None}
    assert problem_from(problem.answer()).as_dict() == problem.as_dict()
