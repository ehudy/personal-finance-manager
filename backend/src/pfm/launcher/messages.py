"""Showing messages without a desktop framework: in the terminal, or as a page in the browser."""

import html
import sys
import tempfile
import webbrowser
from pathlib import Path

from pfm.errors import Problem
from pfm.version import APP_NAME

_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{app}</title>
<style>body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 40rem; margin: 4rem auto;
padding: 0 1rem; color: #1f2937; }} h1 {{ font-size: 1.25rem; }} p {{ white-space: pre-wrap; }}
small {{ color: #6b7280; }}</style>
</head><body><h1>{title}</h1><p>{advice}</p><small>{app}, code {code}</small></body></html>
"""


def say(text: str) -> None:
    # Started from the desktop shortcut on Windows, there is no terminal to write to.
    if sys.stdout is not None:
        print(text, flush=True)


def problem_page(problem: Problem) -> str:
    values = {"title": problem.title, "advice": problem.advice, "code": problem.code, "app": APP_NAME}
    return _PAGE.format(**{name: html.escape(value) for name, value in values.items()})


def show_problem(problem: Problem, *, browser: bool) -> None:
    if sys.stderr is not None:
        print(f"\n{problem.title}", file=sys.stderr)
        if problem.advice:
            print(problem.advice, file=sys.stderr)
    in_terminal = sys.stderr is not None and sys.stderr.isatty()
    if browser and not in_terminal:
        page = Path(tempfile.gettempdir()) / "personal-finance-manager-message.html"
        page.unlink(missing_ok=True)
        page.write_text(problem_page(problem), encoding="utf-8")
        webbrowser.open(page.as_uri())
