"""The server process: takes the lock, prepares the database, serves until it is asked to stop."""

import json
import logging
import os
import secrets
import signal
import sys
from dataclasses import replace
from pathlib import Path
from types import FrameType

import uvicorn

from pfm.activity import Activity, WhenUnused, shorter_limit
from pfm.api import Context, create_app
from pfm.backup.service import Backups
from pfm.clock import now
from pfm.config import Settings, load_settings
from pfm.db.connection import Database
from pfm.db.migrate import prepare_database
from pfm.errors import Problem
from pfm.logs import start_logging
from pfm.recurring.daily import EveryDay
from pfm.security import Keys
from pfm.system import FolderLock, PortInUse, loopback_socket, write_private
from pfm.version import VERSION

log = logging.getLogger("pfm.server")


def _report(file: Path | None, stage: str, problem: Problem | None = None) -> None:
    """Tell the launcher, which waits for this file, how far the start has come."""
    if file is not None:
        write_private(file, json.dumps({"stage": stage, "problem": problem.as_dict() if problem else None}))


def _serve(settings: Settings, instance: str, report: Path | None) -> None:
    try:
        server_socket = loopback_socket(settings.port)
    except PortInUse:
        raise Problem(
            "port_in_use",
            f"Port {settings.port} is used by another program.",
            f"Close that program, or choose another port in {settings.config_file}",
        ) from None
    port = server_socket.getsockname()[1]
    settings = replace(settings, port=port)
    database: Database | None = None
    every_day: EveryDay | None = None
    when_unused: WhenUnused | None = None
    try:
        prepared = prepare_database(settings, progress=lambda stage: _report(report, stage))
        log.info("database ready, created=%s migrated_from=%s", prepared.created, prepared.migrated_from)
        database = Database(settings.database)
        every_day = EveryDay(database)
        every_day.start()
        secret = secrets.token_urlsafe(32)
        server: uvicorn.Server | None = None

        def stop() -> None:
            if server is not None:
                server.should_exit = True

        activity = Activity()
        when_unused = WhenUnused(activity, database, stop, shorter_limit(settings))
        backups, keys = Backups(settings, database), Keys(secret)
        app = create_app(Context(settings, database, backups, keys, now(), stop, activity, when_unused))
        server = uvicorn.Server(
            uvicorn.Config(
                app, log_config=None, access_log=False, server_header=False, proxy_headers=False,
                ws="none", lifespan="off", timeout_graceful_shutdown=10,
            )
        )  # fmt: skip
        state = {"pid": os.getpid(), "port": port, "instance": instance, "version": VERSION, "secret": secret}
        write_private(settings.state_file, json.dumps(state))
        _report(report, "ready")
        log.info("started version %s on port %d", VERSION, port)
        when_unused.start()
        server.run(sockets=[server_socket])
    finally:
        settings.state_file.unlink(missing_ok=True)
        if when_unused is not None:
            when_unused.end()
        if every_day is not None:
            every_day.stop()
        if database is not None:
            database.close()
        server_socket.close()
        log.info("stopped")


def serve(instance: str, report: Path | None) -> int:
    """Run until stopped. Returns 0 after a normal stop, 1 if the start failed."""

    def finish(_number: int, _frame: FrameType | None) -> None:
        # Uvicorn repeats the signal after its own clean end. Leaving this way lets our cleanup run too.
        sys.exit(0)

    signal.signal(signal.SIGTERM, finish)
    signal.signal(signal.SIGINT, finish)
    try:
        settings = load_settings()
        settings.create_folders()
        start_logging(settings.logs)
        lock = FolderLock(settings.instance_lock)
        # The launcher touches the lock for a moment when it asks whether a server is running.
        if not lock.acquire(wait=2):
            raise Problem("already_running", "The application is already running.")
        try:
            _serve(settings, instance, report)
        finally:
            lock.release()
    except Problem as problem:
        log.error("start failed: %s", problem.code, exc_info=problem.__cause__)
        _report(report, "failed", problem)
        return 1
    except Exception:
        log.exception("start failed unexpectedly")
        unknown = Problem("start_failed", "The application could not start.", "The log has the details.")
        _report(report, "failed", unknown)
        return 1
    return 0
