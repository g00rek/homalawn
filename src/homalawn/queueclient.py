"""A small synchronous client for the phone queue kept by the Homa Lawn service (queue.* methods).

One connection per call. A service that is not there (socket missing, refusing, silent past the
timeout) is `QueueDown`; an error answer from it is `QueueError` with the service's code and message."""
from __future__ import annotations

import itertools
import json
import socket
from pathlib import Path

TIMEOUT_S = 5.0


class QueueDown(Exception):
    """The service cannot be reached."""


class QueueError(Exception):
    """The service answered with an error."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class QueueClient:
    def __init__(self, path: str | Path | None = None, timeout: float = TIMEOUT_S):
        if path is None:
            from .daemon import socket_path
            path = socket_path()
        self.path = Path(path)
        self.timeout = timeout
        self._ids = itertools.count(1)

    def call(self, method: str, params: dict) -> dict:
        rid = next(self._ids)
        line = (json.dumps({"id": rid, "method": method, "params": params}) + "\n").encode()
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(self.timeout)
                sock.connect(str(self.path))
                sock.sendall(line)
                reader = sock.makefile("rb")
                while True:
                    raw = reader.readline()
                    if not raw:
                        raise QueueDown("the service closed the connection")
                    msg = json.loads(raw)
                    if msg.get("id") == rid:
                        break
        except (OSError, ValueError) as e:   # missing, refused, timed out, or not JSON
            raise QueueDown(str(e)) from e
        err = msg.get("error")
        if err:
            raise QueueError(err.get("code", "error"), err.get("message", "The service refused."))
        return msg.get("result") or {}

    @staticmethod
    def _who(key: str, session: str, name: str | None, phone_name: str | None, pid: int | None) -> dict:
        p = {"key": key, "session": session}
        for k, v in (("name", name), ("phone_name", phone_name), ("pid", pid)):
            if v is not None:
                p[k] = v
        return p

    def claim(self, key: str, session: str, name: str, phone_name: str, pid: int | None = None) -> dict:
        return self.call("queue.claim", self._who(key, session, name, phone_name, pid))

    def touch(self, key: str, session: str, name: str | None = None, phone_name: str | None = None,
              pid: int | None = None) -> dict:
        return self.call("queue.touch", self._who(key, session, name, phone_name, pid))

    def release(self, key: str, session: str) -> dict:
        return self.call("queue.release", {"key": key, "session": session})

    def release_session(self, session: str) -> dict:
        """Release `session` on every phone; {"released": whether it was on any line}."""
        return self.call("queue.release_session", {"session": session})

    def status(self) -> dict:
        return self.call("queue.status", {})
