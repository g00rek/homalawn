import hashlib

from homalawn import agentid
from homalawn.agentid import Caller, caller, device_id_of_android_id


def _hc(where):
    return lambda terminal_id: where


def test_no_env_cli_is_not_a_caller():
    assert caller(environ={}, hc=_hc(None), cwd=lambda: "/x/proj") is None


def test_claude_session_id_is_the_session():
    c = caller(environ={"CLAUDE_CODE_SESSION_ID": "abc"}, hc=_hc(None), cwd=lambda: "/x/proj")
    assert c == Caller(session="abc", name="proj", pid=None)


def test_homalawn_session_wins():
    env = {"HOMALAWN_SESSION": "mine", "CLAUDE_CODE_SESSION_ID": "abc", "HOMALAWN_SESSION_PID": "4242"}
    c = caller(environ=env, hc=_hc(None), cwd=lambda: "/x/proj")
    assert (c.session, c.pid) == ("mine", 4242)


def test_bad_pid_is_none():
    env = {"HOMALAWN_SESSION": "mine", "HOMALAWN_SESSION_PID": "nope"}
    assert caller(environ=env, hc=_hc(None), cwd=lambda: "/x/p").pid is None


def test_mcp_without_env_is_mcp_pid(monkeypatch):
    monkeypatch.setattr(agentid.os, "getpid", lambda: 777)
    c = caller(mcp=True, environ={}, hc=_hc(None), cwd=lambda: "/x/proj")
    assert c.session == "mcp:777"


def test_mcp_prefers_env_session():
    assert caller(mcp=True, environ={"CLAUDE_CODE_SESSION_ID": "abc"}, hc=_hc(None), cwd=lambda: "/x/p").session == "abc"


def test_name_from_herdr_tab():
    seen = []

    def hc(tid):
        seen.append(tid)
        return "skills / terminal"
    c = caller(environ={"HOMALAWN_SESSION": "s", "HC_TERMINAL_ID": "t36"}, hc=hc, cwd=lambda: "/x/proj")
    assert c.name == "skills / terminal" and seen == ["t36"]


def test_name_falls_back_to_cwd_when_hc_fails():
    def hc(tid):
        raise OSError("no hc")
    c = caller(environ={"HOMALAWN_SESSION": "s", "HC_TERMINAL_ID": "t36"}, hc=hc, cwd=lambda: "/x/proj/")
    assert c.name == "proj"


def test_name_falls_back_without_terminal_id():
    c = caller(environ={"HOMALAWN_SESSION": "s"}, hc=_hc("never"), cwd=lambda: "/x/proj")
    assert c.name == "proj"


def test_hc_where_parses_json_and_matches_address(monkeypatch):
    out = '{"terminals":[{"address":"t1","where":"a / b"},{"address":"t36","where":"skills / terminal"}]}'

    class R:
        stdout = out
        returncode = 0
    monkeypatch.setattr(agentid.subprocess, "run", lambda *a, **k: R())
    assert agentid._hc_where("t36") == "skills / terminal"
    assert agentid._hc_where("t99") is None


def test_hc_where_bad_json_or_missing_hc_is_none(monkeypatch):
    class R:
        stdout = "garbage"
        returncode = 0
    monkeypatch.setattr(agentid.subprocess, "run", lambda *a, **k: R())
    assert agentid._hc_where("t1") is None

    def boom(*a, **k):
        raise FileNotFoundError("hc")
    monkeypatch.setattr(agentid.subprocess, "run", boom)
    assert agentid._hc_where("t1") is None


def test_device_id_matches_patch_0038_vector():
    want = hashlib.sha256(b"homalawn-device:abc").hexdigest()
    assert device_id_of_android_id("abc") == want
    from homalawn.link import identity
    assert identity.is_device_id(want)
