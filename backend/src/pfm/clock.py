"""Moments as text, in one standard form."""

from datetime import UTC, datetime


def standard(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def now() -> str:
    return standard(datetime.now(UTC))
