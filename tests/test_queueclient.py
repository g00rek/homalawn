import json
import os
import shutil
import socket
import tempfile
import threading

import pytest

from homalawn.queueclient import QueueClient, QueueDown, QueueError


class Server:
    """A one-reply-per-connection unix socket server speaking the service's JSON lines."""

    def __init__(self, reply):
        self.dir = tempfile.mkdtemp(prefix="hq")
        self.path = os.path.join(self.dir, "s.sock")
        self.seen = []
        self.reply = reply
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.bind(self.path)
        self.sock.listen(4)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            with c:
                msg = json.loads(c.makefile("rb").readline())
                self.seen.append(msg)
                out = self.reply(msg)
                if out is not None:
                    c.sendall((json.dumps(out) + "\n").encode())

    def close(self):
        self.sock.close()
        shutil.rmtree(self.dir, ignore_errors=True)


@pytest.fixture
def server():
    made = []

    def make(reply):
        srv = Server(reply)
        made.append(srv)
        return srv
    yield make
    for srv in made:
        srv.close()


def test_claim_sends_the_method_and_returns_the_result(server):
    srv = server(lambda m: {"id": m["id"], "result": {"held": True}})
    c = QueueClient(srv.path)
    assert c.claim("k", "s1", "tab", "Pixel", pid=7) == {"held": True}
    m = srv.seen[0]
    assert m["method"] == "queue.claim"
    assert m["params"] == {"key": "k", "session": "s1", "name": "tab", "phone_name": "Pixel", "pid": 7}


def test_touch_release_status(server):
    srv = server(lambda m: {"id": m["id"], "result": {"phones": []} if m["method"] == "queue.status" else {}})
    c = QueueClient(srv.path)
    assert c.touch("k", "s1", "tab", "Pixel") == {}
    assert srv.seen[0]["params"] == {"key": "k", "session": "s1", "name": "tab", "phone_name": "Pixel"}
    assert c.release("k", "s1") == {}
    assert srv.seen[1]["params"] == {"key": "k", "session": "s1"}
    assert c.status() == {"phones": []}
    assert c.release_session("s1") == {}
    assert srv.seen[-1]["method"] == "queue.release_session" and srv.seen[-1]["params"] == {"session": "s1"}


def test_an_error_reply_raises_queue_error_with_code_and_message(server):
    srv = server(lambda m: {"id": m["id"], "error": {"code": "not_holder", "message": "Pixel is in use by a."}})
    with pytest.raises(QueueError) as e:
        QueueClient(srv.path).touch("k", "s", "n", "P")
    assert e.value.code == "not_holder" and str(e.value) == "Pixel is in use by a."


def test_a_missing_socket_is_queue_down(tmp_path):
    with pytest.raises(QueueDown):
        QueueClient(str(tmp_path / "none.sock")).status()


def test_a_refusing_socket_is_queue_down(tmp_path):
    d = tempfile.mkdtemp(prefix="hq")
    path = os.path.join(d, "dead.sock")
    s = socket.socket(socket.AF_UNIX)
    s.bind(path)   # bound, never listening: connection refused
    try:
        with pytest.raises(QueueDown):
            QueueClient(path).status()
    finally:
        s.close()
        shutil.rmtree(d, ignore_errors=True)


def test_a_silent_service_times_out_as_queue_down(server):
    srv = server(lambda m: None)
    with pytest.raises(QueueDown):
        QueueClient(srv.path, timeout=0.2).status()


def test_the_default_path_is_the_service_socket(monkeypatch, tmp_path):
    monkeypatch.setenv("HOMALAWN_SOCKET", str(tmp_path / "x.sock"))
    assert QueueClient().path == tmp_path / "x.sock"
