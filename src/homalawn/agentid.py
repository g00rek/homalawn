"""Who is calling Homa Lawn, and which phone it is: the two facts the phone queue needs.

A caller is a session (from the environment), with a display name (its Herdr tab, else its folder).
A phone is named by its device id, the same hash the phone reports (patch 0038).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from typing import Callable, Mapping


@dataclass
class Caller:
    session: str
    name: str
    pid: int | None   # HOMALAWN_SESSION_PID when set; else None and the service resolves liveness


def device_id_of_android_id(aid: str) -> str:
    """Lowercase hex SHA-256 of "homalawn-device:" + ANDROID_ID, UTF-8: exactly DeviceId.kt (patch 0038)."""
    return hashlib.sha256(f"homalawn-device:{aid}".encode("utf-8")).hexdigest()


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
           hc: Callable[[str], str | None] = _hc_where, cwd: Callable[[], str] = os.getcwd) -> Caller | None:
    """HOMALAWN_SESSION, else CLAUDE_CODE_SESSION_ID, else (MCP server only) "mcp:<pid>". A bare CLI
    with none of them is not a caller (None): it is never queued."""
    session = environ.get("HOMALAWN_SESSION") or environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        if not mcp:
            return None
        session = f"mcp:{os.getpid()}"
    try:
        pid = int(environ["HOMALAWN_SESSION_PID"])
    except (KeyError, ValueError):
        pid = None
    return Caller(session=session, name=_name(environ, hc, cwd), pid=pid)
