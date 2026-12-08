import pytest
from homalawn import config, ops


@pytest.fixture
def paired(tmp_path, monkeypatch):
    """A paired fake phone answering over real TLS on localhost, and an adb serial configured."""
    from fake_link import FakeLinkPhone, make_cert
    from homalawn.link import identity
    from homalawn.link.identity import Peer
    from test_session import FakeDevice
    monkeypatch.setenv("HOMALAWN_CONFIG", str(tmp_path / "cfg" / "config.toml"))
    monkeypatch.delenv("HOMALAWN_SERIAL", raising=False)
    monkeypatch.delenv("HOMALAWN_PHONE", raising=False)
    config.save_serial("emu-2")  # the adb fallback (a named serial would mean adb, never the link)
    monkeypatch.setattr("homalawn.link.discovery.browse", lambda timeout=3.0: [])
    ident = identity.ensure()
    phone = FakeLinkPhone(make_cert(tmp_path / "phone"), FakeDevice(tmp_path), trust=[ident.cert],
                          pinned={ident.fingerprint}, name="Pixel")
    identity.save_peer(Peer(fp=phone.fp, name="Pixel", hosts=[phone.addr]))
    yield phone
    phone.close()


def test_session_picks_the_paired_link_and_names_its_target(paired):
    s = ops.Session()
    assert s.transport().name == "link"
    assert s.target() == "via link (Pixel)"


def test_status_returns_text_and_data(paired):
    r = ops.status(ops.Session())
    assert "Pixel" in r.text and r.data["default_home"] in (True, False)


def test_write_announces_target_through_notify_and_never_prints(paired, capsys):
    said = []
    s = ops.Session(notify=said.append)
    with pytest.raises(ops.OpError):
        ops.remove(s, "com.not.there")  # whatever the fake answers, the target is announced first
    assert said[0] == "via link (Pixel)"
    assert capsys.readouterr().out == ""


def test_reset_drops_the_cached_transport(paired):
    s = ops.Session()
    t1 = s.transport()
    s.reset()
    assert s.transport() is not t1


def test_bad_app_spec_is_an_op_error_with_cli_wording(paired, monkeypatch):
    from homalawn import apps as apps_mod
    monkeypatch.setattr(apps_mod, "list_apps", lambda t: [])
    with pytest.raises(ops.OpError, match="has no launchable activity on this phone"):
        ops.place(ops.Session(), "p.missing", 0, 1, 1)


class _Stub:
    """A session whose transport answers launcher.update_status with `answer` (or raises it)."""

    def __init__(self, answer):
        self.answer = answer
        self._t = self

    name = "link"

    def transport(self):
        return self

    def call(self, method, params=None):
        assert method == "launcher.update_status"
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_a_write_left_for_the_unlock_says_so_in_its_notes():
    from homalawn.session import DEFERRED_NOTE

    class La:
        deferred = False

        def home_guard(self, require=True, notify=None):
            import contextlib
            return contextlib.nullcontext()
    la, notes = La(), []

    def write():
        la.deferred = True          # wait_loaded found the phone locked and did not wait
        return "look-1"
    assert ops._write(_Stub(None), la, write, notes) == "look-1"
    assert notes == [DEFERRED_NOTE]


def test_a_home_screen_that_did_not_reload_is_not_a_broken_link():
    from homalawn.session import NotLoaded
    s = _Stub(None)

    def boom():
        raise NotLoaded("Lawnchair did not finish loading its home screen within 60s")
    with pytest.raises(ops.OpError) as e:
        ops._run(s, boom)
    assert e.value.code == ops.NOT_LOADED and e.value.transport is False
    assert str(e.value) == "link failed: Lawnchair did not finish loading its home screen within 60s"


class _Phone:
    """A session whose link answers from `answers` (method -> value or exception); records calls."""

    def __init__(self, answers, name="link"):
        self.answers, self.name, self.calls = answers, name, []
        self.label, self.address, self._t = "Pixel", "100.1.2.3:47100", self

    def transport(self):
        return self

    def call(self, method, params=None):
        self.calls.append(method)
        a = self.answers[method]
        if isinstance(a, Exception):
            raise a
        return a


def test_phone_info_reads_the_phone_without_asking_for_photo_access():
    from homalawn.transport import ProviderError
    s = _Phone({"launcher.ping": {"version": "15", "default_home": True},
                "launcher.app_info": {"versionName": "15.0-homalawn", "versionCode": 7, "sha256": "ab"},
                "screen.status": {"enabled": False, "restricted": None}})
    d = ops.phone_info(s).data
    assert d["address"] == "100.1.2.3:47100"
    assert d["app"] == {"versionName": "15.0-homalawn", "versionCode": 7, "sha256": "ab"}
    assert d["permissions"] == {"default_home": True, "screen_control": False, "wallpaper_backup": None}
    assert "launcher.request_media_permission" not in s.calls        # that one posts a notification
    old = _Phone({"launcher.ping": {"version": "14", "default_home": False},
                  "launcher.app_info": ProviderError("unknown method", code="unknown_method"),
                  "screen.status": ProviderError("unknown method", code="unknown_method")})
    d = ops.phone_info(old).data
    assert d["app"] == {"versionName": "14"} and d["permissions"]["screen_control"] is None


def test_permissions_of_reports_local_network_and_leaves_an_unreported_key_unknown():
    """local_network (patch 0037) is one of the phone's permissions; a build from before it does not
    report the key, which is None (unknown), never False (not allowed)."""
    new = {"local_network": False, "home": True, "background": True, "notifications": True,
           "screen_control": False, "install_updates": True}
    assert ops.permissions_of({"permissions": new}) == new
    old = {k: v for k, v in new.items() if k != "local_network"}
    assert ops.permissions_of({"permissions": old}) == old | {"local_network": None}
    assert ops.permissions_of({"version": "15"}) is None


def test_build_key_from_the_install_time_else_the_apk_sha256():
    """Our builds share one versionName and versionCode: the connection check tells them apart by
    launcher.ping's installed_at (no extra call), or the APK sha256 of a build without it."""
    from homalawn.transport import ProviderError, TransportError
    new = _Phone({"launcher.ping": {"version": "15", "installed_at": 1760000000000}})
    assert ops._build(new, new.call("launcher.ping")) == "installed:1760000000000"
    assert new.calls == ["launcher.ping"]
    old = _Phone({"launcher.ping": {"version": "15"}, "launcher.app_info": {"versionName": "15", "sha256": "AB"}})
    assert ops._build(old, old.call("launcher.ping")) == "sha256:ab"
    for answer in (ProviderError("unknown method", code="unknown_method"), TransportError("gone"), {"versionName": "15"}):
        none = _Phone({"launcher.ping": {"version": "15", "installed_at": True}, "launcher.app_info": answer})
        assert ops._build(none, none.call("launcher.ping")) is None


def test_app_update_sends_the_newest_build_and_says_what_happened(monkeypatch, tmp_path):
    from homalawn import update
    apk = tmp_path / "x.apk"
    apk.write_bytes(b"apk")
    seen = {}

    def send(say, link, path):
        seen["link"], seen["path"] = link, path
        say("Sending x.apk (0.0 MB) to Pixel over the link.")
        say("Updated.")
        return update.INSTALLED
    monkeypatch.setattr(update, "send", send)
    s = _Phone({})
    r = ops.app_update(s)
    assert r.text == "Updated." and r.notes == ["Sending x.apk (0.0 MB) to Pixel over the link."]
    # no build named: send picks the newest build of the app the phone runs
    assert r.data == {"outcome": "installed"} and seen == {"link": s, "path": None}
    ops.app_update(s, apk)
    assert seen["path"] == apk
    monkeypatch.setattr(update, "send", lambda say, link, path: (_ for _ in ()).throw(update.UpdateError("no")))
    with pytest.raises(ops.OpError, match="^no$"):
        ops.app_update(s)
    with pytest.raises(ops.OpError, match="over the Homa Lawn link"):
        ops.app_update(_Phone({}, name="adb"))


def test_peer_named_ambiguous_lists_fingerprints(monkeypatch):
    from homalawn.link import identity
    peers = [identity.Peer(fp="a" * 64, name="Pixel 8"), identity.Peer(fp="b" * 64, name="Pixel 8")]
    monkeypatch.setattr(identity, "load_peers", lambda: peers)
    with pytest.raises(ops.OpError) as e:
        ops._peer_named("Pixel 8")
    assert "aaaaaaaa…" in str(e.value) and "bbbbbbbb…" in str(e.value)
    assert ops._peer_named("bbbbbbbb").fp == "b" * 64


def test_a_forgotten_phone_reports_its_own_message_not_a_joined_reason(paired):
    paired.pinned.clear()
    paired.handlers["link.hello"] = lambda p: ({"paired": False, "forgotten": True, "v": 1}, None)
    from homalawn.link import identity
    with pytest.raises(ops.OpError, match="forgot this computer"):
        ops._link_to(identity.load_peers())


def test_look_state_asks_the_phone_for_its_look_book():
    class T:
        def call(self, m, params=None):
            assert m == "launcher.look_state"
            return {"source": None, "scope": "latest", "you": {"key": None, "shown": False}, "applied": None}

    class S:
        def transport(self):
            return T()
    assert ops.look_state(S())["scope"] == "latest"


def test_no_openssl_is_one_sentence_for_every_caller(tmp_path, monkeypatch):
    """A computer without openssl has no key to dial a phone with: the CLI, the agent tools and the
    service all get NO_OPENSSL from the op, not a traceback."""
    from homalawn.link import identity
    monkeypatch.setenv("HOMALAWN_CONFIG", str(tmp_path / "c" / "config.toml"))
    monkeypatch.delenv("HOMALAWN_SERIAL", raising=False)
    identity.save_peer(identity.Peer(fp="a" * 64, name="Pixel", hosts=["127.0.0.1:9"]))

    def no_openssl(argv, *a, **k):
        raise FileNotFoundError(argv[0])
    monkeypatch.setattr(identity.subprocess, "run", no_openssl)
    with pytest.raises(ops.OpError) as e:
        ops.Session(via="link").transport()
    assert str(e.value) == identity.NO_OPENSSL


# -- undo / restore say what they undid; snapshot list names the phone -----------------------------
@pytest.fixture
def snaps(tmp_path, monkeypatch):
    from homalawn import snapshots
    monkeypatch.setenv("HOMALAWN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("HOMALAWN_CONFIG", str(tmp_path / "cfg" / "config.toml"))
    return snapshots


class _Home:
    deferred = False

    def __init__(self, name):
        self.name = name

    def undo(self):
        return self.name, []

    def restore(self, name, force=False):
        return []

    import contextlib

    @contextlib.contextmanager
    def home_guard(self, require=True, notify=None):
        yield


def _stub_writer(monkeypatch, la):
    monkeypatch.setattr(ops, "_writer", lambda s: la)
    monkeypatch.setattr(ops, "_run", lambda s, fn, notes=None: fn())


def test_undo_names_the_title_then_the_snapshot(snaps, monkeypatch):
    snaps.save("home-20261112-100000", {"a": b"1"}, device="adb:x", meta={"section": "home", "changes": 3})
    _stub_writer(monkeypatch, _Home("home-20261112-100000"))
    r = ops.undo(ops.Session())
    assert r.text == "Undid: Home screen: 3 changes (home-20261112-100000)" and r.data == "home-20261112-100000"


def test_restore_names_the_title_then_the_snapshot(snaps, monkeypatch):
    snaps.save("look-20261112-100000", {"a": b"1"}, device="adb:x", meta={"section": "style", "theme": "Tokyo Night"})
    _stub_writer(monkeypatch, _Home("x"))
    r = ops.snapshot_restore(ops.Session(), "look-20261112-100000")
    assert r.text == "Restored: Wallpaper & style: Tokyo Night (look-20261112-100000)"
    assert r.data == "look-20261112-100000"


def test_snapshot_list_names_paired_phones_and_gives_titles(snaps):
    from homalawn.link import identity
    from homalawn.link.identity import Peer
    identity.save_peer(Peer(fp="ab" * 32, name="Pixel", hosts=[]))
    snaps.save("home-20261112-100000", {"a": b"1"}, device="link:" + "ab" * 32, meta={"section": "home", "changes": 1})
    snaps.save("home-20261112-110000", {"a": b"1"}, device="link:" + "cd" * 32, meta={"section": "home", "changes": 2})
    snaps.save("home-20261112-120000", {"a": b"1"})
    r = ops.snapshot_list(ops.Session())
    by = {row["name"]: row for row in r.data}
    assert by["home-20261112-100000"]["phone"] == "Pixel" and by["home-20261112-100000"]["device"] == "link:" + "ab" * 32
    assert by["home-20261112-110000"]["phone"] == "cdcdcdcd"
    assert by["home-20261112-120000"]["phone"] == "(unknown phone)"
    lines = r.text.splitlines()
    assert "home-20261112-100000  Pixel  Home screen: 1 change" in lines
    assert "home-20261112-110000  cdcdcdcd  Home screen: 2 changes" in lines


# -- the phone queue gate ------------------------------------------------------------------------
from homalawn import agentid  # noqa: E402
from homalawn.queueclient import QueueDown, QueueError  # noqa: E402

ME = agentid.Caller(session="s-me", name="wallpaper-tab", pid=11)
BUSY = "Pixel is in use by other-tab (since 14:02). phone_claim waits for it."


class FakeQueue:
    def __init__(self):
        self.calls = []
        self.touch_error = None
        self.claims = []        # answers for successive claim calls
        self.state = {"phones": []}

    def touch(self, key, session, name=None, phone_name=None, pid=None):
        self.calls.append(("touch", key, session, name, phone_name, pid))
        if self.touch_error is not None:
            raise self.touch_error
        return {}

    def claim(self, key, session, name, phone_name, pid=None):
        self.calls.append(("claim", key, session, name, phone_name, pid))
        return self.claims.pop(0)

    def release(self, key, session):
        self.calls.append(("release", key, session))
        return {}

    def release_session(self, session):
        self.calls.append(("release_session", session))
        return {"released": self.state != "nothing held"}

    def status(self):
        self.calls.append(("status",))
        return self.state


class FakeT:
    name = "link"
    label = "Pixel"

    def __init__(self, device_id="dev-1"):
        self._id = device_id

    def device_id(self):
        if isinstance(self._id, Exception):
            raise self._id
        return self._id


def gated(queue, transport=None, caller=ME):
    s = ops.Session(caller=caller, queue=queue)
    s._t = transport if transport is not None else FakeT()
    return s


def test_no_caller_never_touches_queue():
    q = FakeQueue()
    s = gated(q, caller=None)
    assert s.transport() is s._t
    assert q.calls == []


def test_caller_on_free_phone_claims_and_acts():
    q = FakeQueue()
    s = gated(q)
    assert s.transport() is s._t
    assert q.calls == [("touch", "dev-1", "s-me", "wallpaper-tab", "Pixel", 11)]


def test_every_op_touches_even_with_a_cached_transport():
    q = FakeQueue()
    s = gated(q)
    s.transport()
    s.transport()
    assert [c[0] for c in q.calls] == ["touch", "touch"]


def test_caller_on_held_phone_fails_phone_busy_naming_holder():
    q = FakeQueue()
    q.touch_error = QueueError("not_holder", BUSY)
    with pytest.raises(ops.OpError) as e:
        gated(q).transport()
    assert str(e.value) == BUSY and e.value.code == "phone_busy"


def test_adb_fallback_is_gated_on_same_device_id(paired, monkeypatch):
    """The automatic fallback: the link does not answer, so the session falls back to adb; the touch key
    is the adb phone's device id, the same one the link would have used."""
    from homalawn.link import identity
    from homalawn.link.identity import Peer
    identity.save_peer(Peer(fp=paired.fp, name="Pixel", hosts=[paired.addr], device_id="same-id"))
    q = FakeQueue()
    ops.Session(caller=ME, queue=q).transport()   # the link answers
    monkeypatch.setattr(ops, "_link_to", lambda peers, only_hosts=None: (None, "Pixel does not answer"))
    monkeypatch.setattr(ops, "AdbTransport", lambda serial: FakeT("same-id"))
    s = ops.Session(caller=ME, queue=q, notify=lambda m: None)
    assert s.transport().name == "link" and s._t.label == "Pixel"   # FakeT stands in for adb
    assert [c[1] for c in q.calls] == ["same-id", "same-id"]


def test_link_and_adb_key_one_phone_alike_by_homa_lawns_own_id(paired, monkeypatch):
    """Over adb the key is the device id Homa Lawn reports in launcher.ping (patch 0038), the same one
    the link learned, never one computed from the shell's ANDROID_ID (another value on Android 8+)."""
    from homalawn.adb import AdbTransport
    from homalawn.link import identity
    from homalawn.link.identity import Peer
    did = "c" * 64
    identity.save_peer(Peer(fp=paired.fp, name="Pixel", hosts=[paired.addr], device_id=did))

    class PingDevice:
        serial = "emu-1"

        def call(self, method, arg=None, extras=None):
            assert method == "ping"
            return {"version": "15", "device_id": did}
    q = FakeQueue()
    ops.Session(caller=ME, queue=q).transport()   # the link answers
    monkeypatch.setattr(ops, "_link_to", lambda peers, only_hosts=None: (None, "Pixel does not answer"))
    monkeypatch.setattr(ops, "AdbTransport", lambda serial: AdbTransport(device=PingDevice()))
    monkeypatch.setattr(ops, "_single_device", lambda: "emu-1")
    s = ops.Session(caller=ME, queue=q, notify=lambda m: None)
    assert s.transport().name == "adb"
    assert [c[1] for c in q.calls] == [did, did]


@pytest.mark.parametrize("bad", [None, ops.AdbError("device offline")])
def test_missing_device_id_refuses(bad):
    q = FakeQueue()
    with pytest.raises(ops.OpError, match=r"Cannot tell which phone Pixel is, so it cannot be reserved"):
        gated(q, FakeT(bad)).transport()
    assert q.calls == []


def test_service_down_queue_down():
    q = FakeQueue()
    q.touch_error = QueueDown("gone")
    with pytest.raises(ops.OpError) as e:
        gated(q).transport()
    assert e.value.code == "queue_down"
    assert str(e.value) == ("The Homa Lawn service is not running, so the phone cannot be reserved: start it with "
                            "`homalawn desktop install` (or `homalawn serve`).")


def test_other_service_errors_pass_through_with_their_code():
    q = FakeQueue()
    q.touch_error = QueueError("invalid", "key must be text.")
    with pytest.raises(ops.OpError) as e:
        gated(q).transport()
    assert e.value.code == "invalid"


def test_phone_list_and_select_not_gated(paired):
    from homalawn.link import identity
    from homalawn.link.identity import Peer
    identity.save_peer(Peer(fp=paired.fp, name="Pixel", hosts=[paired.addr], device_id="dev-9"))
    q = FakeQueue()
    s = ops.Session(caller=ME, queue=q)
    ops.phone_list(s)
    ops.phone_select(s, "Pixel")
    assert q.calls == []
    s.transport()   # an op after the select is gated
    assert [c[0] for c in q.calls] == ["touch"]


def test_phone_claim_waits_until_release():
    q = FakeQueue()
    q.claims = [{"held": False, "holder": "other-tab", "since": 0, "place": 1, "ahead": []},
                {"held": False, "holder": "other-tab", "since": 0, "place": 1, "ahead": []},
                {"held": True}]
    slept = []
    r = ops.phone_claim(gated(q), wait_s=300, poll_s=3, sleep=slept.append)
    assert r.text == "Pixel is yours until you call phone_release (or 10 minutes without an action)."
    assert slept == [3, 3]
    assert [c[0] for c in q.calls] == ["claim"] * 3
    assert q.calls[0] == ("claim", "dev-1", "s-me", "wallpaper-tab", "Pixel", 11)


def test_phone_claim_returns_place_after_wait_runs_out(monkeypatch):
    q = FakeQueue()
    q.claims = [{"held": False, "holder": "other-tab", "since": 0, "place": 2, "ahead": ["x"]}] * 50
    clock = {"t": 0.0}
    monkeypatch.setattr(ops.time, "monotonic", lambda: clock["t"])

    def sleep(n):
        clock["t"] += n
    r = ops.phone_claim(gated(q), wait_s=10, poll_s=3, sleep=sleep)
    assert r.text == ("Still waiting: place 2, Pixel is in use by other-tab. "
                      "Call phone_claim again to keep your place.")
    assert len(q.calls) == 4


def test_phone_claim_without_a_caller_says_nothing_to_reserve():
    q = FakeQueue()
    r = ops.phone_claim(gated(q, caller=None))
    assert r.text == "Nothing to reserve: commands typed by you are never queued."
    assert q.calls == []


def test_phone_release_and_queue():
    q = FakeQueue()
    s = gated(q)
    assert ops.phone_release(s).text == "Released every phone this session held."
    assert q.calls == [("release_session", "s-me")]   # every phone, not only the selected one; nothing dialled
    q.state = {"phones": [
        {"key": "a", "phone": "Pixel", "holder": None, "waiting": []},
        {"key": "b", "phone": "Fold", "holder": {"name": "tab-1", "since": 0}, "waiting": [{"name": "x", "since": 0}, {"name": "y", "since": 0}]}]}
    lines = ops.phone_queue(s).text.splitlines()
    import time as _t
    at = _t.strftime("%H:%M", _t.localtime(0))
    assert lines == ["Pixel: free", f"Fold: in use by tab-1 since {at}; waiting: x, y"]
    assert [c[0] for c in q.calls] == ["release_session", "status"]


def test_phone_release_says_when_nothing_was_held():
    q = FakeQueue()
    q.state = "nothing held"
    assert ops.phone_release(gated(q)).text == "This session held no phone."


def test_phone_claim_service_down_is_queue_down():
    class Down(FakeQueue):
        def claim(self, *a, **k):
            raise QueueDown("x")
    with pytest.raises(ops.OpError) as e:
        ops.phone_claim(gated(Down()))
    assert e.value.code == "queue_down"


class FakeAdbT:
    """An adb transport stand-in: a serial, the id its phone reports, and the installs it was asked for."""
    name = "adb"
    installed: list = []

    def __init__(self, serial, ids):
        self.serial, self.label, self._id = serial, serial, ids[serial]
        self.device = self

    def device_id(self):
        if isinstance(self._id, Exception):
            raise self._id
        return self._id

    def install(self, apk):
        FakeAdbT.installed.append((self.serial, apk))


def _adb_world(monkeypatch, ids):
    FakeAdbT.installed = []
    monkeypatch.setattr(ops, "_adb_devices", lambda: list(ids))
    monkeypatch.setattr(ops, "AdbTransport", lambda serial: FakeAdbT(serial, ids))


def test_install_uses_adb_serial_with_matching_device_id_only(monkeypatch, tmp_path):
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"x")
    _adb_world(monkeypatch, {"goo-1": "other-id", "no-homa": "adb:no-homa", "test-1": "dev-1"})
    r = ops.install(gated(FakeQueue()), str(apk))
    assert FakeAdbT.installed == [("test-1", str(apk))]
    assert r.text == "Installed app-debug.apk on Pixel over adb."


def test_install_on_an_adb_phone_without_homa_lawns_id_goes_to_its_serial(monkeypatch, tmp_path):
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"x")
    _adb_world(monkeypatch, {"goo-1": "other-id", "test-1": "adb:test-1"})
    ops.install(gated(FakeQueue(), FakeT("adb:test-1")), str(apk))
    assert FakeAdbT.installed == [("test-1", str(apk))]


def test_install_without_matching_adb_says_what_to_do(monkeypatch, tmp_path):
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"x")
    _adb_world(monkeypatch, {"goo-1": "other-id"})
    with pytest.raises(ops.OpError) as e:
        ops.install(gated(FakeQueue()), str(apk))
    assert str(e.value) == ("Pixel is not on adb from this computer, so the app cannot be installed: connect it "
                            "with `homalawn connect` (wireless debugging), then try again.")
    assert FakeAdbT.installed == []


def test_install_is_gated(monkeypatch, tmp_path):
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"x")
    _adb_world(monkeypatch, {"test-1": "dev-1"})
    q = FakeQueue()
    q.touch_error = QueueError("not_holder", BUSY)
    with pytest.raises(ops.OpError) as e:
        ops.install(gated(q), str(apk))
    assert e.value.code == "phone_busy" and FakeAdbT.installed == []


def test_install_failure_carries_adbs_message(monkeypatch, tmp_path):
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"x")
    _adb_world(monkeypatch, {"test-1": "dev-1"})
    def boom(self, a):
        raise ops.AdbError("Failure [INSTALL_FAILED_VERSION_DOWNGRADE]")
    monkeypatch.setattr(FakeAdbT, "install", boom)
    with pytest.raises(ops.OpError, match="INSTALL_FAILED_VERSION_DOWNGRADE"):
        ops.install(gated(FakeQueue()), str(apk))


SHARED = {"uri": "content://media/external/video/media/7"}


class FakeShareT(FakeT):
    """A phone over the link: the file arrives in launcher.share_chunk pieces; it answers
    launcher.share (or fails the real share with `error`; `old`: a build without launcher.share)."""
    name = "link"

    def __init__(self, error=None, old=False):
        super().__init__()
        self.sent = []
        self.error = error
        self.old = old
        self.pieces = []
        self.got = bytearray()

    def write_private(self, name, data):
        raise AssertionError("a share is sent in pieces")

    def request(self, method, params=None, blob=None):
        assert method == "launcher.share_chunk" and params["offset"] == len(self.got)
        self.pieces.append(len(blob))
        self.got += blob
        return {"path": f"/data/user/0/app.homalawn/files/omalawn/{params['name']}", "received": len(self.got)}, None

    def call(self, method, params=None):
        from homalawn.transport import NotSupported, ProviderError
        if method == "screen.tree":   # the settled screen after the share: not what these tests look at
            raise NotSupported("no screen control in this fake")
        self.sent.append(("call", method, params))
        if self.old:
            raise ProviderError(f"unknown method {method}", code="unknown_method")
        if params == {"check": True}:
            return {"ok": True}
        if self.error is not None:
            raise self.error
        return SHARED


FakeShareLink = FakeShareT


def test_share_stages_then_calls_launcher_share(tmp_path):
    clip = tmp_path / "Film 1.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    t, q = FakeShareT(), FakeQueue()
    r = ops.share(gated(q, t), str(clip), "com.instagram.android", text="Hello #film")
    check, (c, method, params) = t.sent
    assert check == ("call", "launcher.share", {"check": True})   # asked before any bytes go
    assert bytes(t.got) == clip.read_bytes() and t.pieces == [len(t.got)]
    assert c == "call" and method == "launcher.share" and params["path"].endswith(".mp4")
    assert params == {"path": params["path"], "mime": "video/mp4",
                      "package": "com.instagram.android", "text": "Hello #film", "name": "Film 1.mp4"}
    assert r.text == "Opened com.instagram.android's share screen with Film 1.mp4 on Pixel."
    assert r.data == SHARED
    assert q.calls and q.calls[0][0] == "touch"   # a phone action: it reserves the phone


def test_share_over_adb_refuses_before_sending_anything(tmp_path):
    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x")
    t = FakeShareT()
    t.name, t.label = "adb", "emulator-5560"
    with pytest.raises(ops.OpError) as e:
        ops.share(gated(FakeQueue(), t), str(clip), "com.instagram.android")
    assert str(e.value) == ("Sharing needs Homa Lawn's link to emulator-5560, which does not answer now; check the "
                            "phone is on the same network and try again.")
    assert t.sent == [] and t.pieces == []


def test_share_keeps_the_phone_with_every_piece(tmp_path):
    """A long transfer is one action of many pieces: each piece refreshes the idle clock, so the
    phone is never lost in the middle of a film."""
    f = tmp_path / "a.mp4"
    f.write_bytes(b"0123456789")
    t, q = FakeShareT(), FakeQueue()
    ops.share(gated(q, t), str(f), "com.x", chunk=4)
    assert t.pieces == [4, 4, 2]
    assert [c[0] for c in q.calls] == ["touch"] * 4   # the action itself, then one per piece


def test_share_stops_when_the_phone_is_taken_in_the_middle(tmp_path):
    f = tmp_path / "a.mp4"
    f.write_bytes(b"0123456789")
    q = FakeQueue()

    class Taken(FakeShareT):
        def request(self, method, params=None, blob=None):
            q.touch_error = QueueError("not_holder", BUSY)   # lost after the first piece
            return super().request(method, params, blob)
    t = Taken()
    with pytest.raises(ops.OpError) as e:
        ops.share(gated(q, t), str(f), "com.x", chunk=4)
    assert e.value.code == "phone_busy" and t.pieces == [4]


def test_share_over_link_sends_pieces_of_at_most_8_mib_never_reading_whole(tmp_path, monkeypatch):
    from pathlib import Path
    big = tmp_path / "film.mp4"
    data = bytes(range(256)) * ((2 * (8 << 20) + 5) // 256) + b"tail!"
    big.write_bytes(data)

    def whole(self):
        raise AssertionError("read whole")
    monkeypatch.setattr(Path, "read_bytes", whole)
    t = FakeShareLink()
    r = ops.share(gated(FakeQueue(), t), str(big), "com.zhiliaoapp.musically")
    assert t.pieces == [8 << 20, 8 << 20, len(data) - (16 << 20)] and bytes(t.got) == data
    (_, _, check), (_, _, params) = t.sent
    assert check == {"check": True} and params["path"].endswith(".mp4") and params["name"] == "film.mp4"
    assert r.data == SHARED


def test_share_over_link_resumes_where_the_phone_says(tmp_path):
    from homalawn.transport import ProviderError
    f = tmp_path / "a.png"
    f.write_bytes(b"0123456789")

    class Lossy(FakeShareLink):
        refused = False

        def request(self, method, params=None, blob=None):
            if params["offset"] == 4 and not self.refused:
                self.refused, self.got = True, self.got[:2]   # the phone kept only 2 bytes
                raise ProviderError("bad_offset: send from 2", code="bad_offset", data={"expected": 2})
            return super().request(method, params, blob)
    t = Lossy()
    ops.share(gated(FakeQueue(), t), str(f), "com.x", chunk=4)
    assert bytes(t.got) == b"0123456789" and t.pieces == [4, 4, 4]


def test_share_sends_no_text_when_none_given(tmp_path):
    pic = tmp_path / "cover.PNG"
    pic.write_bytes(b"\x89PNG")
    t = FakeShareT()
    ops.share(gated(FakeQueue(), t), str(pic), "com.zhiliaoapp.musically")
    params = t.sent[-1][2]
    assert params["mime"] == "image/png" and "text" not in params


def test_share_rejects_other_types(tmp_path):
    doc = tmp_path / "notes.txt"
    doc.write_text("x")
    t = FakeShareT()
    with pytest.raises(ops.OpError, match="notes.txt"):
        ops.share(gated(FakeQueue(), t), str(doc), "com.instagram.android")
    assert t.sent == []


def test_share_on_old_build_says_update(tmp_path):
    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x")
    t = FakeShareT(old=True)
    with pytest.raises(ops.OpError) as e:
        ops.share(gated(FakeQueue(), t), str(clip), "com.instagram.android")
    assert str(e.value) == "Homa Lawn on Pixel is too old to share files; update it (`homalawn update`)."
    assert t.sent == [("call", "launcher.share", {"check": True})]   # nothing was copied
    assert t.pieces == []


def test_share_no_app_names_package(tmp_path):
    from homalawn.transport import ProviderError
    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x")
    t = FakeShareT(ProviderError("no_app: nothing takes it", code="no_app"))
    with pytest.raises(ops.OpError, match="com.instagram.android") as e:
        ops.share(gated(FakeQueue(), t), str(clip), "com.instagram.android")
    assert e.value.code == "no_app"


# -- the phone's gallery (patch 0041) -------------------------------------------------------------
class FakeGalleryT(FakeShareT):
    def call(self, method, params=None):
        if method == "launcher.gallery_put" and params != {"check": True} and not self.old and self.error is None:
            self.sent.append(("call", method, params))
            return {"uri": "content://media/external/images/media/9", "name": "cover (1).jpg",
                    "folder": "Pictures/Homa Lawn"}
        return super().call(method, params)


def test_gallery_put_stages_then_saves_and_names_what_the_gallery_gave(tmp_path):
    pic = tmp_path / "cover.jpg"
    pic.write_bytes(b"\xff\xd8\xff\xe0jpeg")
    t, q = FakeGalleryT(), FakeQueue()
    r = ops.gallery_put(gated(q, t), str(pic))
    check, (_, method, params) = t.sent
    assert check == ("call", "launcher.gallery_put", {"check": True})   # asked before any bytes go
    assert bytes(t.got) == pic.read_bytes()
    assert method == "launcher.gallery_put" and params == {"path": params["path"], "mime": "image/jpeg",
                                                            "name": "cover.jpg"}
    assert r.text == ("Saved cover (1).jpg in Pictures/Homa Lawn on Pixel "
                      "(content://media/external/images/media/9).")
    assert r.data["name"] == "cover (1).jpg" and r.data["uri"].endswith("/9")
    assert q.calls and q.calls[0][0] == "touch"   # a phone action: it reserves the phone


def test_gallery_put_on_an_old_phone_copies_nothing(tmp_path):
    pic = tmp_path / "a.png"
    pic.write_bytes(b"x")
    t = FakeGalleryT(old=True)
    with pytest.raises(ops.OpError) as e:
        ops.gallery_put(gated(FakeQueue(), t), str(pic))
    assert "too old to put files in its gallery" in str(e.value) and t.pieces == []


def test_gallery_put_refuses_what_is_not_a_picture_or_video(tmp_path):
    doc = tmp_path / "notes.txt"
    doc.write_text("x")
    with pytest.raises(ops.OpError) as e:
        ops.gallery_put(gated(FakeQueue(), FakeGalleryT()), str(doc))
    assert "cannot be put in the gallery" in str(e.value)


def test_gallery_delete_refuses_what_homa_lawn_did_not_make():
    from homalawn.transport import ProviderError
    t = FakeGalleryT(error=ProviderError("not_ours: no", code="not_ours"))
    with pytest.raises(ops.OpError) as e:
        ops.gallery_delete(gated(FakeQueue(), t), "content://media/external/images/media/1")
    assert "not a picture or video Homa Lawn put in the gallery" in str(e.value)


def test_gallery_delete_removes_it():
    t = FakeGalleryT()
    r = ops.gallery_delete(gated(FakeQueue(), t), "content://media/external/images/media/9")
    assert t.sent == [("call", "launcher.gallery_delete", {"uri": "content://media/external/images/media/9"})]
    assert r.text == "Removed content://media/external/images/media/9 from Pixel's gallery."


# -- --via adb with a phone named takes only that phone (2026-12-02: it took the one adb device) ---
def _peers(monkeypatch, **ids):
    from homalawn.link import identity
    from homalawn.link.identity import Peer
    for i, (name, dev) in enumerate(ids.items()):
        identity.save_peer(Peer(fp=f"{i:064x}", name=name, device_id=dev))


def test_via_adb_with_a_named_phone_takes_the_device_with_its_id(monkeypatch):
    _peers(monkeypatch, Goophone="goo-id", Testphone="test-id")
    _adb_world(monkeypatch, {"goo-1": "goo-id", "test-1": "test-id"})
    t = ops.Session(via="adb", phone="Testphone").transport()
    assert t.serial == "test-1"


def test_via_adb_with_a_named_phone_not_on_adb_never_takes_another(monkeypatch):
    _peers(monkeypatch, Goophone="goo-id", Testphone="test-id")
    _adb_world(monkeypatch, {"goo-1": "goo-id"})
    with pytest.raises(ops.OpError) as e:
        ops.Session(via="adb", phone="Testphone").transport()
    assert str(e.value).startswith("Testphone is not on adb from this computer")
