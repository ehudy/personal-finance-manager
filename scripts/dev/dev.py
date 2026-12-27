"""Runs the development version: the server, and the interface with immediate updates.

It has its own data folder and port, so it never touches real data. Stop with Ctrl+C.

With --finished it is built and served as in a release. This is for trying the latest state of the application,
and is what try.command and try.cmd do. With --demo it starts with the invented household instead, which has a data
folder and a port of its own. This is what demo.command and demo.cmd do.
"""

import argparse
import os
import socket
import subprocess
import time
import webbrowser

from tools import FRONTEND, ROOT, Application, Problem, node_env, npm, run, run_script, vite

from pfm.config import Settings, load_settings
from pfm.launcher import control
from pfm.launcher.install import database_command

INTERFACE = ("127.0.0.1", 5173)


def interface_answers() -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(INTERFACE) == 0


def run_finished(settings: Settings, *, browser: bool, reset: bool) -> None:
    print("Building the latest version ...", flush=True)
    run(npm("run", "build"), folder=FRONTEND, env=node_env(), what="Building the interface")
    control.stop(settings)
    if reset:
        print("Creating the demo data ...", flush=True)
        database_command(settings, Application(ROOT), "reset-demo")
    try:
        control.start(settings, Application(ROOT), browser=browser)
        print(f"This is the {settings.environment} version. Its data is in {settings.data}")
        input("Press Enter here to stop it.\n")
    finally:
        control.stop(settings)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the development version")
    parser.add_argument("--finished", action="store_true", help="build it and run it as in a release")
    parser.add_argument("--demo", action="store_true", help="the same, with invented data")
    parser.add_argument("--reset", action="store_true", help="with --demo: bring back its original data")
    parser.add_argument("--no-browser", action="store_true", help="print the address instead of opening it")
    options = parser.parse_args()
    if options.reset and not options.demo:
        parser.error("only the demo can be reset")
    settings = load_settings({**os.environ, "PFM_ENV": "demo" if options.demo else "development"})
    if options.finished or options.demo:
        run_finished(settings, browser=not options.no_browser, reset=options.reset)
        return 0
    if interface_answers():
        raise Problem("port_in_use", f"Port {INTERFACE[1]} is in use.", "Is the development version already running?")
    control.stop(settings)
    os.environ.setdefault("PFM_STOP_AFTER_SECONDS", "0")  # never, because looking at the code is no use of it
    server = control.launch(settings, Application(ROOT))
    interface = subprocess.Popen(vite(), cwd=FRONTEND, env=node_env())
    try:
        while not interface_answers():
            if interface.poll() is not None:
                raise Problem("interface_failed", "The interface did not start.")
            time.sleep(0.1)
        address = f"http://{INTERFACE[0]}:{INTERFACE[1]}/#key={server.call('POST', 'key')['key']}"
        print(f"Data folder: {settings.data}", flush=True)
        if options.no_browser or not webbrowser.open(address):
            print(f"Open within two minutes: {address}", flush=True)
        interface.wait()
    finally:
        interface.terminate()
        interface.wait()
        control.stop(settings)
    return 0


if __name__ == "__main__":
    run_script(main)
