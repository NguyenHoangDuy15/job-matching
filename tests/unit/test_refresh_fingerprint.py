"""S7-D04: kho tin trong RAM chỉ dựng lại khi dữ liệu nguồn đổi (dấu vân tay), quá hạn tối đa
thì vẫn dựng lại; lấy dấu vân tay lỗi thì dựng lại như cũ."""

import time

from ranking.refresh import RefreshingIndex


def _wait(cond, timeout=2.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("hết thời gian chờ")


def _holder(fp, max_age=100_000):
    builds = {"n": 0}

    def build():
        builds["n"] += 1
        return f"index-{builds['n']}"

    now = [0.0]
    h = RefreshingIndex(build, refresh_seconds=10, clock=lambda: now[0],
                        fingerprint=lambda: fp["v"], max_age_seconds=max_age)  # fmt: skip
    return h, builds, now


def _tick(h, now, t):
    now[0] = t
    h.peek()
    _wait(lambda: not h._building)


def test_unchanged_data_is_not_rebuilt():
    fp = {"v": ("1586", "2026-12-01")}
    h, builds, now = _holder(fp)
    assert h.get() == "index-1"
    _tick(h, now, 11)
    _tick(h, now, 22)
    assert builds["n"] == 1 and h.skipped == 2 and h.peek() == "index-1"


def test_changed_data_is_rebuilt():
    fp = {"v": ("1586", "a")}
    h, builds, now = _holder(fp)
    h.get()
    fp["v"] = ("1590", "b")  # lượt crawl thêm tin
    _tick(h, now, 11)
    assert builds["n"] == 2 and h.peek() == "index-2"
    _tick(h, now, 22)  # không đổi nữa → giữ
    assert builds["n"] == 2


def test_rebuild_after_max_age_even_if_unchanged():
    fp = {"v": "x"}
    h, builds, now = _holder(fp, max_age=30)
    h.get()
    _tick(h, now, 11)
    assert builds["n"] == 1
    _tick(h, now, 31)
    assert builds["n"] == 2


def test_fingerprint_error_falls_back_to_rebuild():
    calls = {"n": 0}

    def fp():
        calls["n"] += 1
        if calls["n"] > 1:
            raise OSError("pooler closed")
        return "x"

    builds = {"n": 0}
    now = [0.0]

    def build():
        builds["n"] += 1
        return builds["n"]

    h = RefreshingIndex(build, 10, clock=lambda: now[0], fingerprint=fp)
    h.get()
    _tick(h, now, 11)
    assert builds["n"] == 2 and h.last_error is None
