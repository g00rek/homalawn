"""The phone's gallery from the computer (patch 0041, `launcher.gallery_put` / `gallery_delete`) on
the test AVD (HOMALAWN_SERIAL=emulator-5560), over the real link: a generated picture goes into
Pictures/Homa Lawn under its name with no app opened, a second one of the same name gets the name the
gallery gives it, and delete removes Homa Lawn's own entry and refuses anything else."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_device_seam import crash_log, needs_avd  # noqa: E402
from test_device_share import _session, _top_package  # noqa: E402

pytestmark = [pytest.mark.device, needs_avd]


@pytest.fixture
def cover(tmp_path):
    ffmpeg = shutil.which("ffmpeg") or pytest.skip("no ffmpeg to make the test picture")
    out = tmp_path / "gallery test cover.jpg"
    subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240", "-frames:v", "1",
                    str(out)], check=True)
    return out


def test_gallery_put_then_delete(link_transport, d, cover):
    from homalawn import ops
    d.shell("logcat", "-b", "crash", "-c")
    d.shell("input", "keyevent", "KEYCODE_HOME")
    top = _top_package(d)
    uris = []
    try:
        r = ops.gallery_put(_session(link_transport), str(cover))
        uris.append(r.data["uri"])
        assert r.data["name"] == cover.name and r.data["folder"] == "Pictures/Homa Lawn"
        row = d.shell("content", "query", "--uri", r.data["uri"], "--projection",
                      "_display_name:_size:relative_path:is_pending")
        assert f"_display_name={cover.name}" in row and f"_size={cover.stat().st_size}" in row
        assert "relative_path=Pictures/Homa Lawn/" in row and "is_pending=0" in row
        assert _top_package(d) == top   # no app opened
        assert "share-" not in d.shell("run-as", d.package, "ls", "files/omalawn")

        again = ops.gallery_put(_session(link_transport), str(cover))
        uris.append(again.data["uri"])
        assert again.data["uri"] != r.data["uri"] and again.data["name"] != cover.name

        ops.gallery_delete(_session(link_transport), r.data["uri"])
        uris.remove(r.data["uri"])
        assert "_display_name" not in d.shell("content", "query", "--uri", r.data["uri"])
        with pytest.raises(ops.OpError) as e:
            ops.gallery_delete(_session(link_transport), r.data["uri"])
        assert e.value.code == "not_found"
        assert crash_log(d) == ""
    finally:
        for u in uris:
            d.shell("content", "delete", "--uri", u)


def test_gallery_delete_refuses_another_apps_entry(link_transport, d, cover):
    from homalawn import ops
    with pytest.raises(ops.OpError) as e:
        ops.gallery_delete(_session(link_transport), "content://settings/system/volume_ring")
    assert e.value.code == "not_ours"
