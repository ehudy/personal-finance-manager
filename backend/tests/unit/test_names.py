"""When two names are the same."""

import sys
import unicodedata

import pytest
from hypothesis import given
from hypothesis import strategies as st

from pfm.errors import Problem
from pfm.names import LONGEST, clean, comparable, quoted, required

SAME = [
    ("Corner Shop", " corner  shop "),
    ("Corner Shop", "CORNER\u00a0SHOP"),
    ("Corner Shop", "Corner\tShop\n"),
    ("Corner Shop", "\u200fCorner Shop\u200e"),
    ("Corner Shop", "Cor\u00adner Shop"),
    ("Joe's", "Joe\u2019s"),
    ('בע"מ', "בע״מ"),
    ('בע"מ', "בע\u201dמ"),
    ("ז'בוטינסקי", "ז׳בוטינסקי"),
    ("בר-אילן", "בר־אילן"),
    ("North - South", "North \u2013 South"),
    ("Café", "Cafe\u0301"),
    ("STRASSE", "Straße"),
    ("Shop 24", "Shop \uff12\uff14"),
]
DIFFERENT = [("Corner Shop", "CornerShop"), ("Shop 1", "Shop 2"), ("בנק", "בנקים"), ("Cafe", "Café"), ("A.B", "AB")]


@pytest.mark.parametrize(("one", "other"), SAME)
def test_the_same_name(one: str, other: str) -> None:
    assert comparable(one) == comparable(other)


@pytest.mark.parametrize(("one", "other"), DIFFERENT)
def test_different_names(one: str, other: str) -> None:
    assert comparable(one) != comparable(other)


def test_a_name_is_kept_as_it_was_written() -> None:
    assert clean("  Joe\u2019s   SHOP \u200e") == "Joe\u2019s SHOP"
    assert clean("בע״מ  דוגמה") == "בע״מ דוגמה"
    assert clean("👨\u200d👩\u200d👧 Family") == "👨\u200d👩\u200d👧 Family"


INVISIBLE = ["", "   ", "\u200e", "\u200d", "\n\t", "\u00ad", "\ud800", "\u3164", "\uffa0 \u115f", "\u2800", "\ufe0f"]


@pytest.mark.parametrize("name", INVISIBLE, ids=ascii)
def test_a_name_that_cannot_be_seen_is_refused(name: str) -> None:
    with pytest.raises(Problem) as problem:
        required(name)
    assert (problem.value.code, problem.value.field) == ("name_missing", "name")


@pytest.mark.parametrize("name", ["7", "?", "€", "א", "店", "🙂", "\U0001fffe", "\ue000", "\u3164 Shop"], ids=ascii)
def test_whatever_can_be_seen_is_a_name(name: str) -> None:
    """Also a sign that this version of Python does not know yet."""
    assert required(name) == name


def test_half_a_character_is_removed() -> None:
    """A browser can cut a text in the middle of an emoji. It could not be saved."""
    assert clean("Shop \ud83d") == "Shop"
    assert quoted(clean("\udc00Shop")).encode() == b'"\xe2\x81\xa8Shop\xe2\x81\xa9"'


def test_a_very_long_name_is_refused() -> None:
    assert required("x" * LONGEST) == "x" * LONGEST
    with pytest.raises(Problem) as problem:
        required("x" * (LONGEST + 1))
    assert problem.value.code == "name_too_long"


@given(st.text())
def test_cleaning_and_comparing_are_stable(text: str) -> None:
    assert clean(clean(text)) == clean(text)
    assert comparable(clean(text)) == comparable(text)
    assert comparable(f"  {text}  ") == comparable(text)


def test_every_single_character_is_stable() -> None:
    """The saved form of a payee must not change when it is computed again."""
    unstable = []
    for code in range(sys.maxunicode + 1):
        if unicodedata.category(chr(code)) not in {"Cs", "Cn"}:
            name = f"a{chr(code)}b"
            saved = comparable(name)
            if saved != name and comparable(saved) != saved:
                unstable.append(f"U+{code:04X}")
    assert unstable == []
