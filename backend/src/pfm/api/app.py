"""Puts the application together."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp

from pfm.api.context import Context
from pfm.api.interface import Interface
from pfm.api.routes import router
from pfm.errors import Problem
from pfm.security import Gate
from pfm.version import APP_NAME, VERSION

log = logging.getLogger("pfm.api")


def _answer(problem: Problem) -> JSONResponse:
    return JSONResponse(problem.answer(), problem.status)


def build_api() -> FastAPI:
    """The API without its gate. Used directly only to describe it."""
    # The usual documentation page would load scripts from the internet, so there is none.
    app = FastAPI(title=APP_NAME, version=VERSION, openapi_url=None)
    app.include_router(router)

    @app.exception_handler(Problem)
    def explained(_: Request, problem: Problem) -> JSONResponse:
        return _answer(problem)

    @app.exception_handler(HTTPException)
    def refused(_: Request, error: HTTPException) -> JSONResponse:
        return _answer(Problem("not_allowed", "This is not possible here.", status=error.status_code))

    @app.exception_handler(RequestValidationError)
    def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        # Only the place and kind of a mistake are logged, never the value.
        log.warning("invalid request: %s", [(item["loc"], item["type"]) for item in error.errors()])
        return _answer(Problem("invalid_request", "The request is not valid.", status=422))

    @app.exception_handler(Exception)
    def unexpected(_: Request, __: Exception) -> JSONResponse:
        # The gate writes the error to the log.
        return _answer(Problem("internal_error", "Something went wrong.", "The log has the details.", status=500))

    return app


def create_app(context: Context) -> ASGIApp:
    app = build_api()
    app.state.context = context
    app.mount("/", Interface())
    return Gate(app, port=context.settings.port, keys=context.keys, activity=context.activity)
