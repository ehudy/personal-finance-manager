"""Start, stop and status."""

import contextlib
import json
import re
import secrets
import shutil
import time
import webbrowser
from dataclasses import replace
from pathlib import Path

from pfm.config import Environment, Settings
from pfm.errors import Problem, problem_from
from pfm.launcher.application import Application
from pfm.launcher.messages import say
from pfm.launcher.running import RunningServer, read_state
from pfm.system import FolderLock, background_process, end_process, wait_for_end
from pfm.version import VERSION

START_SECONDS = 60
STOP_SECONDS = 20
MIGRATION_SECONDS = 30 * 60
DEMO_SECONDS = 5 * 60


def _read_report(file: Path) -> tuple[str, Problem | None]:
    try:
        report = json.loads(file.read_text(encoding="utf-8"))
        problem = report["problem"]
        return str(report["stage"]), problem_from(problem) if problem else None
    except OSError, ValueError, KeyError, TypeError:
        return "", None


def _is_migrating(settings: Settings) -> bool:
    return any(_read_report(file)[0] == "migrating" for file in settings.run.glob("start-*.json"))


def _where_it_runs(settings: Settings) -> Settings:
    """Normally these settings. A server that was started before `data_folder` was changed uses the earlier folder."""
    last = settings.last_database()
    if last and last != settings.database:
        earlier = replace(settings, data=last.parent)
        with contextlib.suppress(OSError):
            if FolderLock(earlier.instance_lock).held_by_someone():
                return earlier
    return settings


def find_running(settings: Settings) -> RunningServer | None:
    """The healthy server of this data folder. Waits if one is just starting or stopping."""
    lock = FolderLock(settings.instance_lock)
    begin = time.monotonic()
    while lock.held_by_someone():
        running = read_state(settings)
        if running and running.health():
            return running
        limit = MIGRATION_SECONDS if _is_migrating(settings) else START_SECONDS
        if time.monotonic() - begin > limit:
            raise Problem(
                "not_responding",
                "The application is running but does not respond.",
                "Stop it, then start it again.",
            )
        time.sleep(0.2)
    return None


def launch(settings: Settings, application: Application) -> RunningServer:
    """Start the server in the background and wait until it is healthy."""
    settings.create_folders()
    if application.is_package and not settings.config_file.exists():  # on a Mac, a package needs no setup
        shutil.copyfile(application.root / "config.example.toml", settings.config_file)
    for report in settings.run.glob("start-*.json"):
        # Newer ones may belong to another start that is just happening, and disappear at any moment.
        with contextlib.suppress(OSError):
            if time.time() - report.stat().st_mtime > 2 * MIGRATION_SECONDS:
                report.unlink()
    instance = secrets.token_hex(8)
    report = settings.run / f"start-{instance}.json"
    output = settings.logs / "server-output.log"
    broken = Problem(
        "start_failed",
        "The application could not start.",
        f"Run the setup again. It repairs the installation and keeps your data. Details are in {output}",
    )
    try:
        process = background_process(
            application.command("serve", "--instance", instance, "--report", str(report)),
            folder=application.root, output=output, env=settings.for_programs(),
        )  # fmt: skip
    except OSError as error:
        raise broken from error
    deadline = time.monotonic() + START_SECONDS
    announced = False
    try:
        while True:
            ended = process.poll() is not None
            stage, problem = _read_report(report)
            if problem and problem.code == "already_running":
                # Someone else started it at the same moment. One server is enough.
                other = find_running(settings)
                if other:
                    return other
            if problem:
                raise problem
            if stage == "creating" and settings.environment is Environment.DEMO and not announced:
                say("Creating the demo data. Please wait ...")
                deadline, announced = time.monotonic() + DEMO_SECONDS, True
            if stage == "migrating" and not announced:
                say("Updating the database. Please wait ...")
                deadline, announced = time.monotonic() + MIGRATION_SECONDS, True
            running = read_state(settings)
            if running and running.instance == instance and running.health():
                process.returncode = 0  # It stays when the launcher ends, so Python must not warn about it.
                return running
            if ended:
                raise broken
            if time.monotonic() > deadline:
                raise Problem("start_timeout", "The application did not start in time.", f"See {settings.logs}")
            time.sleep(0.1)
    except BaseException:
        # Also after Ctrl+C, no half-started server may stay behind.
        if process.poll() is None:
            end_process(process.pid, instance)
        raise
    finally:
        with contextlib.suppress(OSError):
            report.unlink(missing_ok=True)


def refuse_during_update(settings: Settings) -> None:
    if FolderLock(settings.update_lock).held_by_someone():
        raise Problem("update_running", "The application is being updated.", "Wait until the update has finished.")


def is_older(version: str, than: str) -> bool:
    first, second = (tuple(int(part) for part in re.findall(r"\d+", text)) for text in (version, than))
    return first < second


def start(settings: Settings, application: Application, *, browser: bool = True) -> None:
    application.require_installed()
    refuse_during_update(settings)
    if _where_it_runs(settings) != settings:
        say("Another data folder was chosen. Closing the earlier one ...")
        stop(settings)
    running = find_running(settings)
    if running and is_older(running.version, VERSION):
        # The new version was installed next to the old one, which was never stopped.
        say(f"Version {running.version} is still running. Changing to version {VERSION} ...")
        stop(settings)
        running = None
    if running:
        say("The application is already running.")
    else:
        say("Starting ...")
        running = launch(settings, application)
    open_in_browser(running, browser=browser)


def open_in_browser(running: RunningServer, *, browser: bool) -> None:
    address = running.address_with_key()
    if browser and webbrowser.open(address):
        say(f"Opened in your browser: {running.address}")
    else:
        say(f"Open this address in your browser within two minutes:\n{address}")


def _wait_until_free(lock: FolderLock, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while lock.held_by_someone():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def stop(settings: Settings) -> bool:
    """Stop the server. Returns False if there was none."""
    settings = _where_it_runs(settings)
    lock = FolderLock(settings.instance_lock)
    if not lock.held_by_someone():
        return False
    running = read_state(settings)
    if running:
        with contextlib.suppress(OSError):
            running.call("POST", "stop")
    if _wait_until_free(lock, STOP_SECONDS):
        if running:
            wait_for_end(running.pid, running.instance)
        return True
    if _is_migrating(settings):
        raise Problem("migrating", "The database is being updated.", "Wait until it is finished, then try again.")
    running = read_state(settings) or running
    if running and end_process(running.pid, running.instance) and _wait_until_free(lock, 10):
        settings.state_file.unlink(missing_ok=True)
        return True
    raise Problem("stop_failed", "The application did not stop.", "Restart the computer, then try again.")


def status(settings: Settings) -> int:
    """Print the state. Returns 0 if healthy, 1 if there is a problem, 3 if it is not running."""
    settings = _where_it_runs(settings)
    if not FolderLock(settings.instance_lock).held_by_someone():
        say("Not running.")
        return 3
    running = read_state(settings)
    health = running.health() if running else None
    if running is None or health is None:
        say("Running, but not healthy. Stop it, then start it again.")
        return 1
    say(f"Running and healthy: version {health['version']}, {running.address}, database {health['revision']}")
    return 0
