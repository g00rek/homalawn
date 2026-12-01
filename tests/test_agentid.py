from homalawn import agentid
from homalawn.agentid import Caller, caller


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


# -- one Claude session is one caller: its `claude` process ------------------------------------
def _procs(table):
    """A fake /proc: pid -> (comm, parent pid); a pid not in it is gone."""
    def proc(pid):
        if pid not in table:
            raise FileNotFoundError(pid)
        return table[pid]
    return proc


TREE = {50: ("python3", 40), 40: ("bash", 30), 30: ("claude", 20), 20: ("claude", 10), 10: ("zsh", 1)}


def test_claude_ancestor_is_the_nearest():
    assert agentid.claude_ancestor(50, _procs(TREE)) == 30
    assert agentid.claude_ancestor(30, _procs(TREE)) == 30


def test_claude_ancestor_none_without_one_or_when_proc_is_gone():
    assert agentid.claude_ancestor(5, _procs({5: ("python3", 4), 4: ("bash", 1)})) is None
    assert agentid.claude_ancestor(5, _procs({5: ("python3", 4)})) is None
    assert agentid.claude_ancestor(5, _procs({5: ("a", 6), 6: ("b", 5)})) is None   # a loop ends


def test_claude_process_is_the_session_before_its_session_id():
    c = caller(environ={"CLAUDE_CODE_SESSION_ID": "abc"}, hc=_hc(None), cwd=lambda: "/x/proj", claude_pid=lambda: 30)
    assert c == Caller(session="claude:30", name="proj", pid=30)


def test_mcp_server_and_bash_of_one_claude_are_one_caller():
    """The MCP server's and a Bash command's environments differ (a /clear or resume changes the
    session id in one of them); the `claude` process they both run under does not."""
    mcp = caller(mcp=True, environ={"CLAUDE_CODE_SESSION_ID": "old"}, hc=_hc(None), cwd=lambda: "/p",
                 claude_pid=lambda: 30)
    bash = caller(environ={"CLAUDE_CODE_SESSION_ID": "new"}, hc=_hc(None), cwd=lambda: "/p", claude_pid=lambda: 30)
    assert mcp.session == bash.session == "claude:30" and mcp.pid == bash.pid == 30


def test_homalawn_session_wins_over_the_claude_process():
    c = caller(environ={"HOMALAWN_SESSION": "chat:1", "HOMALAWN_SESSION_PID": "9"}, hc=_hc(None),
               cwd=lambda: "/p", claude_pid=lambda: 30)
    assert (c.session, c.pid) == ("chat:1", 9)


def test_bare_cli_under_no_claude_is_never_queued():
    assert caller(environ={}, hc=_hc(None), cwd=lambda: "/p", claude_pid=lambda: None) is None


def test_session_name_from_the_environment_wins():
    c = caller(environ={"HOMALAWN_SESSION": "chat:1", "HOMALAWN_SESSION_NAME": "Homa Lawn chat", "HC_TERMINAL_ID": "t1"},
               hc=_hc("tab"), cwd=lambda: "/p")
    assert c.name == "Homa Lawn chat"
