"""Sharing a file from the computer into an app (patch 0039, `launcher.share`) on the test AVD
(HOMALAWN_SERIAL=emulator-5560), over the real link: a small generated mp4 is staged, put in the
gallery and handed to Google Messages' share screen (an app the Google Play image ships that takes
ACTION_SEND video/mp4); the top activity must then be Messages'. A package that takes no shared
video answers no_app."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_device_seam import crash_log, needs_avd  # noqa: E402

pytestmark = [pytest.mark.device, needs_avd]
TARGET = "com.google.android.apps.messaging"


@pytest.fixture
def clip(tmp_path):
    ffmpeg = shutil.which("ffmpeg") or pytest.skip("no ffmpeg to make the test video")
    out = tmp_path / "share test.mp4"
    subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10",
                    "-t", "1", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


@pytest.fixture
def film(tmp_path):
    """A real mp4 over the link's 32 MiB blob (random noise does not compress): about 37 MB."""
    ffmpeg = shutil.which("ffmpeg") or pytest.skip("no ffmpeg to make the test video")
    out = tmp_path / "big film.mp4"
    subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i",
                    "nullsrc=s=640x480:r=25,geq=random(1)*255:128:128", "-t", "4", "-c:v", "mpeg4",
                    "-q:v", "1", "-pix_fmt", "yuv420p", str(out)], check=True)
    assert out.stat().st_size > 32 << 20
    return out


def _top_package(d) -> str | None:
    dump = d.shell("dumpsys", "activity", "activities")
    m = re.search(r"topResumedActivity=ActivityRecord\{\S+ \S+ ([\w.]+)/", dump)
    return m.group(1) if m else None


def _session(t):
    from homalawn import ops
    s = ops.Session()
    s._t = t   # the session's paired link; no caller, so no phone queue
    return s


def _share_and_check(link_transport, d, f):
    from homalawn import ops
    pkg = d.package
    if TARGET not in d.shell("pm", "list", "packages", TARGET):
        pytest.skip(f"{TARGET} is not on this AVD")
    d.shell("logcat", "-b", "crash", "-c")
    d.shell("input", "keyevent", "KEYCODE_HOME")
    uri = None
    try:
        r = ops.share(_session(link_transport), str(f), TARGET, text="Homa Lawn share test")
        uri = r.data["uri"]
        assert r.text == f"Opened {TARGET}'s share screen with {f.name} on {link_transport.label}."
        assert uri.startswith("content://media/")
        top = None
        for _ in range(40):
            top = _top_package(d)
            if top == TARGET:
                break
            time.sleep(0.25)
        assert top == TARGET
        row = d.shell("content", "query", "--uri", uri, "--projection", "_display_name:_size:relative_path")
        assert f"_display_name={f.name}" in row and f"_size={f.stat().st_size}" in row
        assert "relative_path=Movies/Homa Lawn/" in row
        staged = d.shell("run-as", pkg, "ls", "files/omalawn")
        assert "share-" not in staged   # the staged copy is gone
        assert crash_log(d) == ""
    finally:
        d.shell("am", "force-stop", TARGET)
        d.shell("input", "keyevent", "KEYCODE_HOME")
        if uri:
            d.shell("content", "delete", "--uri", uri)


def test_share_opens_the_apps_share_screen(link_transport, d, clip):
    _share_and_check(link_transport, d, clip)


def test_share_a_film_over_32_mib_goes_in_pieces(link_transport, d, film):
    _share_and_check(link_transport, d, film)


def test_share_to_an_app_that_takes_no_video_says_no_app(link_transport, d, clip):
    from homalawn import ops
    with pytest.raises(ops.OpError) as e:
        ops.share(_session(link_transport), str(clip), "com.android.settings")
    assert e.value.code == "no_app" and "com.android.settings" in str(e.value)
    assert "share-" not in d.shell("run-as", d.package, "ls", "files/omalawn")


def test_share_refuses_a_path_outside_homa_lawns_folder(link_transport):
    from homalawn.transport import ProviderError
    with pytest.raises(ProviderError) as e:
        link_transport.call("launcher.share", {"path": "/sdcard/Download/x.mp4", "mime": "video/mp4",
                                               "package": TARGET})
    assert e.value.code == "bad_path"



def test_adb_and_the_link_key_this_phone_alike(link_transport, d):
    """The phone queue, share's hold on the phone and install's adb match all key a phone by the
    device id Homa Lawn reports: over adb (launcher.ping through the provider) it must be the one the
    link learned, else one phone gets two lines and install never finds it."""
    from homalawn.adb import AdbTransport
    from homalawn.link import identity
    over_adb = AdbTransport(d.serial, package=d.package).device_id()
    assert identity.is_device_id(over_adb)
    assert over_adb == link_transport.device_id()
