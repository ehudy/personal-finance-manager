"""Talking to the running server."""

import http.client
import json
from dataclasses import dataclass
from typing import Any

from pfm.config import Settings

LOOPBACK = "127.0.0.1"
ANSWER_SECONDS = 10


@dataclass(frozen=True)
class RunningServer:
    pid: int
    port: int
    instance: str
    version: str
    secret: str

    @property
    def address(self) -> str:
        return f"http://{LOOPBACK}:{self.port}"

    def call(self, method: str, path: str) -> dict[str, Any]:
        """Ask the server directly. A proxy configured on the computer is never used."""
        connection = http.client.HTTPConnection(LOOPBACK, self.port, timeout=ANSWER_SECONDS)
        try:
            connection.request(method, f"/api/launcher/{path}", headers={"X-PFM-Launcher": self.secret})
            response = connection.getresponse()
            body = response.read()
            if response.status != 200:
                raise OSError(f"status {response.status}")
            answer = json.loads(body)
            return answer if isinstance(answer, dict) else {}
        except (http.client.HTTPException, ValueError) as error:
            raise OSError("no valid answer") from error
        finally:
            connection.close()

    def health(self) -> dict[str, Any] | None:
        try:
            return self.call("GET", "health")
        except OSError:
            return None

    def address_with_key(self) -> str:
        """The key is behind the # sign, so the browser never sends it as part of an address."""
        return f"{self.address}/#key={self.call('POST', 'key')['key']}"


def read_state(settings: Settings) -> RunningServer | None:
    try:
        state = json.loads(settings.state_file.read_text(encoding="utf-8"))
        return RunningServer(
            pid=int(state["pid"]), port=int(state["port"]), instance=str(state["instance"]),
            version=str(state["version"]), secret=str(state["secret"]),
        )  # fmt: skip
    except OSError, ValueError, KeyError, TypeError:
        return None
