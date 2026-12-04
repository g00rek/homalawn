"""One FIFO reservation queue per phone, in memory.

A phone is held by one agent session at a time; others wait in line. A holder that goes idle
or whose process is gone is freed; a waiter that stops asking is dropped. The first waiter
then becomes the holder. No I/O except os.kill(pid, 0) for liveness.
"""

import os
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass


def pid_alive(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            stat = f.read()
        rparen = stat.rfind(b")")
        if rparen != -1 and stat[rparen + 2:rparen + 3] == b"Z":
            return False
    except OSError:
        pass
    return True


@dataclass
class Entry:
    session: str
    name: str
    pid: int
    since: float  # wall clock: when it took the phone (holder) or joined the line (waiter)
    last: float  # clock(): last action (holder) or last time it asked (waiter)


class NotHolder(Exception):
    def __init__(self, holder_name: str | None, since_wall: float | None):
        super().__init__(holder_name)
        self.holder_name = holder_name
        self.since_wall = since_wall


class PhoneQueue:
    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        alive: Callable[[int], bool] = pid_alive,
        idle_s: float = 600,
        waiter_s: float = 120,
    ):
        self._clock, self._wall, self._alive = clock, wall, alive
        self._idle_s, self._waiter_s = idle_s, waiter_s
        self._lines: dict[str, tuple[Entry | None, list[Entry]]] = {}

    def _line(self, key: str) -> tuple[Entry | None, list[Entry]]:
        return self._lines.get(key, (None, []))

    def _promote(self, key: str) -> None:
        holder, waiting = self._line(key)
        if waiting:
            first = waiting.pop(0)
            first.since, first.last = self._wall(), self._clock()
            holder = first
        else:
            holder = None
        self._lines[key] = (holder, waiting)

    def claim(self, key: str, session: str, name: str, pid: int) -> dict:
        holder, waiting = self._line(key)
        now = self._clock()
        if holder is None:
            self._lines[key] = (Entry(session, name, pid, self._wall(), now), waiting)
            return {"held": True}
        if holder.session == session:
            holder.last, holder.pid, holder.name = now, pid, name
            return {"held": True}
        for i, w in enumerate(waiting):
            if w.session == session:
                w.last, w.pid, w.name = now, pid, name
                break
        else:
            waiting.append(Entry(session, name, pid, self._wall(), now))
            i = len(waiting) - 1
        self._lines[key] = (holder, waiting)
        return {
            "held": False,
            "holder": holder.name,
            "since": holder.since,
            "place": i + 1,
            "ahead": [w.name for w in waiting[:i]],
        }

    def touch(self, key: str, session: str) -> None:
        holder, _ = self._line(key)
        if holder is None:
            raise NotHolder(None, None)
        if holder.session != session:
            raise NotHolder(holder.name, holder.since)
        holder.last = self._clock()

    def release(self, key: str, session: str) -> None:
        holder, waiting = self._line(key)
        if holder is not None and holder.session == session:
            self._promote(key)
        else:
            waiting[:] = [w for w in waiting if w.session != session]

    def release_session(self, session: str) -> bool:
        """Release `session` on every phone, whether it holds the phone or waits for it; whether it
        was on any line."""
        was = False
        for key in list(self._lines):
            holder, waiting = self._lines[key]
            was = was or (holder is not None and holder.session == session) or any(
                w.session == session for w in waiting)
            self.release(key, session)
        return was

    def sweep(self) -> list[str]:
        now = self._clock()
        changed = []
        for key in list(self._lines):
            holder, waiting = self._lines[key]
            kept = [
                w for w in waiting if self._alive(w.pid) and now - w.last <= self._waiter_s
            ]
            did = len(kept) != len(waiting)
            waiting[:] = kept
            if holder is not None and (not self._alive(holder.pid) or now - holder.last > self._idle_s):
                self._promote(key)
                did = True
            if did:
                changed.append(key)
        return changed

    def status(self) -> dict:
        return {
            key: {
                "holder": asdict(holder) if holder else None,
                "waiting": [asdict(w) for w in waiting],
            }
            for key, (holder, waiting) in self._lines.items()
        }
