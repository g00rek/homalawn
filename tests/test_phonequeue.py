import os

import pytest

from homalawn.phonequeue import NotHolder, PhoneQueue, pid_alive

KEY = "phone-1"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(alive=lambda pid: True):
    clock = Clock()
    return PhoneQueue(clock=clock, wall=lambda: 5000.0 + clock.t, alive=alive), clock


def test_free_phone_is_held_at_once():
    q, _ = make()
    assert q.claim(KEY, "a", "A", 1) == {"held": True}
    assert q.status()[KEY]["holder"]["name"] == "A"


def test_second_session_waits_with_place_and_holder_name():
    q, _ = make()
    q.claim(KEY, "a", "A", 1)
    r = q.claim(KEY, "b", "B", 2)
    assert r == {"held": False, "holder": "A", "since": 6000.0, "place": 1, "ahead": []}
    r = q.claim(KEY, "c", "C", 3)
    assert r["place"] == 2 and r["ahead"] == ["B"]


def test_claim_again_keeps_place_and_refreshes_last():
    q, clock = make()
    q.claim(KEY, "a", "A", 1)
    q.claim(KEY, "b", "B", 2)
    q.claim(KEY, "c", "C", 3)
    clock.t += 100
    r = q.claim(KEY, "b", "B", 2)
    assert r["place"] == 1
    waiting = q.status()[KEY]["waiting"]
    assert [w["name"] for w in waiting] == ["B", "C"]
    assert waiting[0]["last"] == 1100.0 and waiting[1]["last"] == 1000.0


def test_release_promotes_first_waiter_fifo():
    q, _ = make()
    q.claim(KEY, "a", "A", 1)
    q.claim(KEY, "b", "B", 2)
    q.claim(KEY, "c", "C", 3)
    q.release(KEY, "a")
    assert q.status()[KEY]["holder"]["name"] == "B"
    assert q.claim(KEY, "c", "C", 3)["place"] == 1
    q.release(KEY, "c")  # a waiter leaving the line
    assert [w["name"] for w in q.status()[KEY]["waiting"]] == []
    q.release(KEY, "zzz")  # unknown: no-op
    assert q.status()[KEY]["holder"]["name"] == "B"


def test_touch_by_non_holder_raises_with_holder_name():
    q, _ = make()
    with pytest.raises(NotHolder) as e:
        q.touch(KEY, "x")
    assert (e.value.holder_name, e.value.since_wall) == (None, None)
    q.claim(KEY, "a", "A", 1)
    with pytest.raises(NotHolder) as e:
        q.touch(KEY, "b")
    assert (e.value.holder_name, e.value.since_wall) == ("A", 6000.0)
    q.touch(KEY, "a")


def test_idle_600s_frees_and_promotes():
    q, clock = make()
    q.claim(KEY, "a", "A", 1)
    q.claim(KEY, "b", "B", 2)
    clock.t += 599
    q.claim(KEY, "b", "B", 2)
    assert q.sweep() == []
    clock.t += 2
    assert q.sweep() == [KEY]
    assert q.status()[KEY]["holder"]["name"] == "B"
    clock.t += 599
    q.touch(KEY, "b")
    clock.t += 599
    assert q.sweep() == []  # touch reset the idle clock
    clock.t += 2
    assert q.sweep() == [KEY]
    assert q.status()[KEY]["holder"] is None


def test_dead_holder_pid_frees_on_sweep():
    dead = set()
    q, _ = make(alive=lambda pid: pid not in dead)
    q.claim(KEY, "a", "A", 1)
    q.claim(KEY, "b", "B", 2)
    assert q.sweep() == []
    dead.add(1)
    assert q.sweep() == [KEY]
    assert q.status()[KEY]["holder"]["name"] == "B"


def test_waiter_silent_120s_is_dropped():
    q, clock = make()
    q.claim(KEY, "a", "A", 1)
    q.claim(KEY, "b", "B", 2)
    q.claim(KEY, "c", "C", 3)
    clock.t += 100
    q.claim(KEY, "c", "C", 3)
    q.touch(KEY, "a")
    clock.t += 21
    assert q.sweep() == [KEY]
    assert [w["name"] for w in q.status()[KEY]["waiting"]] == ["C"]


def test_holder_claiming_again_stays_held():
    q, clock = make()
    q.claim(KEY, "a", "A", 1)
    clock.t += 500
    assert q.claim(KEY, "a", "A", 1) == {"held": True}
    clock.t += 500
    assert q.sweep() == []  # the claim counted as an action


def test_pid_alive():
    assert pid_alive(os.getpid())
    assert not pid_alive(2**22 + 12345)


def test_repeat_claim_refreshes_pid_and_name():
    q, _ = make()
    q.claim(KEY, "a", "A", 1)
    q.claim(KEY, "b", "B", 2)
    q.claim(KEY, "a", "A2", 11)
    q.claim(KEY, "b", "B2", 22)
    st = q.status()[KEY]
    assert (st["holder"]["name"], st["holder"]["pid"]) == ("A2", 11)
    assert (st["waiting"][0]["name"], st["waiting"][0]["pid"]) == ("B2", 22)


def test_dead_waiter_is_dropped_on_sweep():
    dead = set()
    q, _ = make(alive=lambda pid: pid not in dead)
    q.claim(KEY, "a", "A", 1)
    q.claim(KEY, "b", "B", 2)
    dead.add(2)
    assert q.sweep() == [KEY]
    st = q.status()[KEY]
    assert st["holder"]["name"] == "A" and st["waiting"] == []


def test_holder_dies_with_no_waiters_leaves_line_free():
    dead = set()
    q, _ = make(alive=lambda pid: pid not in dead)
    q.claim(KEY, "a", "A", 1)
    dead.add(1)
    assert q.sweep() == [KEY]
    assert q.status()[KEY]["holder"] is None
    assert q.claim(KEY, "b", "B", 2) == {"held": True}


def test_release_session_leaves_every_line():
    q = PhoneQueue()
    q.claim("a", "s1", "one", 1)
    q.claim("a", "s2", "two", 1)
    q.claim("b", "s2", "two", 1)
    assert q.release_session("s2") is True
    assert q.release_session("s2") is False   # on no line any more
    st = q.status()
    assert st["a"]["waiting"] == [] and st["a"]["holder"]["session"] == "s1" and st["b"]["holder"] is None


def test_pid_alive_rejects_non_user_pids():
    from homalawn.phonequeue import pid_alive
    assert pid_alive(-1) is False
    assert pid_alive(0) is False
    assert pid_alive(1) is False
