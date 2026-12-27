"""Problems that are explained to the user in plain words."""

from collections.abc import Mapping, Sequence
from typing import Any


class Problem(Exception):
    """Something the user can understand and usually fix.

    `code` is stable and appears in logs. `title` says what happened, `advice` what to do.
    The rest is for the interface: `status` is the HTTP status, `details` a list to show below the
    title, and `field` the name of the input that has to be corrected. With a `confirmation`, the same request is
    accepted if it contains this text.
    """

    def __init__(
        self, code: str, title: str, advice: str = "",
        *, status: int = 400, details: Sequence[str] = (), field: str | None = None, confirmation: str | None = None,
    ) -> None:  # fmt: skip
        super().__init__(title)
        self.code = code
        self.title = title
        self.advice = advice
        self.status = status
        self.details = list(details)
        self.field = field
        self.confirmation = confirmation

    def as_dict(self) -> dict[str, str]:
        """For the launcher. Exactly these three: a launcher of version 0.1.0 fails if there are more."""
        return {"code": self.code, "title": self.title, "advice": self.advice}

    def answer(self) -> dict[str, Any]:
        """For the interface."""
        return {
            **self.as_dict(), "details": self.details, "field": self.field, "confirmation": self.confirmation,
        }  # fmt: skip


def problem_from(answer: Mapping[str, Any]) -> Problem:
    """What another program of ours reported. A newer version may have added something."""
    return Problem(answer["code"], answer["title"], answer["advice"])


def explain(error: BaseException) -> str:
    """What went wrong, for a message on the screen of this computer. Not for logs."""
    if isinstance(error, Problem):
        return f"{error.title}\n{error.advice}".strip()
    if isinstance(error, KeyboardInterrupt):
        return "It was cancelled."
    return f"{type(error).__name__}: {error}"
