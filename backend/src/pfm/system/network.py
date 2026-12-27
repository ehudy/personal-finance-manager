"""The local address of the application, and the certificates that this computer trusts."""

import socket
import subprocess
import sys
import time

LOOPBACK = "127.0.0.1"


class PortInUse(Exception):
    """Another program uses the port."""


def loopback_socket(port: int) -> socket.socket:
    """Reserve the port on this computer's own address. There is deliberately no way to choose another."""
    # After a stop, Windows may keep the port for a moment, until the browser has closed its connections.
    deadline = time.monotonic() + (20 if sys.platform == "win32" else 0)
    while True:
        # macOS would let us share a port with a program that listens on all addresses, so ask first.
        if port and _someone_answers(port):
            raise PortInUse(port)
        try:
            return _reserve(port)
        except OSError as error:
            if time.monotonic() >= deadline:
                raise PortInUse(port) from error
            time.sleep(0.5)


def _someone_answers(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((LOOPBACK, port)) == 0


def _reserve(port: int) -> socket.socket:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # Without this, Windows would let another program take over the port.
            server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Allows starting again at once after a stop.
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((LOOPBACK, port))
    except OSError:
        server.close()
        raise
    server.set_inheritable(False)
    return server


def trusted_certificates() -> str:
    """Certificates that Python does not find by itself. On a Mac, its own list is older than the one of the system."""
    if sys.platform != "darwin":
        return ""
    keychain = "/System/Library/Keychains/SystemRootCertificates.keychain"
    command = ["/usr/bin/security", "find-certificate", "-a", "-p", keychain]
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding="ascii", check=False)
    return done.stdout if done.returncode == 0 else ""
