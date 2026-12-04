"""Who is calling Homa Lawn, and which phone it is: the two facts the phone queue needs.

A caller is a session, with a display name (HOMALAWN_SESSION_NAME, else its Herdr tab, else its folder).
A phone is named by the device id Homa Lawn itself reports (patch 0038), over the link or over adb.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping


@dataclass
class Caller:
    session: str
    name: str
    pid: int | None   # the process whose life ends the claim; None and the service resolves it


def read_proc(pid: int) -> tuple[str, int]:
    """(comm, parent pid) of a process from /proc; raises OSError/ValueError when it is gone."""
    base = Path("/proc") / str(pid)
    comm = (base / "comm").read_text().strip()
    stat = (base / "stat").read_text()
    return comm, int(stat[stat.rindex(")") + 2:].split()[1])


def claude_ancestor(pid: int, proc: Callable[[int], tuple[str, int]] = read_proc) -> int | None:
    """The nearest process named `claude` from `pid` up (itself included), None when there is none."""
    cur, seen = pid, set()
    while cur > 1 and cur not in seen:
        seen.add(cur)
        try:
            comm, parent = proc(cur)
        except (OSError, ValueError, KeyError, IndexError):
            return None
        if comm == "claude":
            return cur
        cur = parent
    return None


def _claude_pid() -> int | None:
    return claude_ancestor(os.getpid())


def _hc_where(terminal_id: str) -> str | None:
    """The Herdr tab (`where`) of terminal `terminal_id`, from `hc ls`; None on any failure."""
    try:
        r = subprocess.run(["hc", "ls"], capture_output=True, text=True, timeout=2)
        if r.returncode != 0:
            return None
        for t in json.loads(r.stdout).get("terminals", []):
            if t.get("address") == terminal_id:
                return t.get("where") or None
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        pass
    return None


def _name(environ: Mapping[str, str], hc: Callable[[str], str | None], cwd: Callable[[], str]) -> str:
    if environ.get("HOMALAWN_SESSION_NAME"):
        return environ["HOMALAWN_SESSION_NAME"]
    tid = environ.get("HC_TERMINAL_ID")
    if tid:
        try:
            where = hc(tid)
        except Exception:
            where = None
        if where:
            return where
    path = cwd()
    return os.path.basename(path.rstrip("/")) or path


def caller(mcp: bool = False, environ: Mapping[str, str] = os.environ,
           hc: Callable[[str], str | None] = _hc_where, cwd: Callable[[], str] = os.getcwd,
           claude_pid: Callable[[], int | None] | None = None) -> Caller | None:
    """HOMALAWN_SESSION (pid: HOMALAWN_SESSION_PID); else the nearest `claude` ancestor process as
    "claude:<pid>", so an MCP server and a Bash command of one Claude session are always the same caller,
    also after /clear or a resume; else CLAUDE_CODE_SESSION_ID; else (MCP server only) "mcp:<pid>".
    A bare CLI with none of them is not a caller (None): it is never queued."""
    pid: int | None = None
    session = environ.get("HOMALAWN_SESSION")
    if session:
        try:
            cand = int(environ["HOMALAWN_SESSION_PID"])
            pid = cand if cand > 1 else None
        except (KeyError, ValueError):
            pid = None
    else:
        cp = (claude_pid or _claude_pid)()
        if cp:
            session, pid = f"claude:{cp}", cp
        else:
            session = environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        if not mcp:
            return None
        session = f"mcp:{os.getpid()}"
    return Caller(session=session, name=_name(environ, hc, cwd), pid=pid)
