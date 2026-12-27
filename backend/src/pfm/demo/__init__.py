"""The invented household of the demo mode. Everything in it is fictional.

It is written with the same functions as the entries of a user, so all rules of the application apply to it. The only
place that calls it is the creation of a database for the demo mode, never of any other one.
"""

from pathlib import Path

from pfm.demo.story import tell


def fill(database: Path) -> None:
    """The last two years of the household, up to today."""
    tell(database)


__all__ = ["fill"]
