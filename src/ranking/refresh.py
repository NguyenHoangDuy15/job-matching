"""Giữ một index trong RAM của API, dựng lại định kỳ ở luồng nền (K: S4-D01, E: S4-D02)."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")
log = logging.getLogger("ranking.refresh")
_SECRET = re.compile(r"(://[^:/@\s]+:)[^@\s]+@|(password=)\S+", re.IGNORECASE)


def safe_error(exc: BaseException) -> str:
    """Tên lỗi + thông báo, đã che mật khẩu trong chuỗi kết nối (không lộ qua log hay /health)."""
    msg = _SECRET.sub(lambda m: (m.group(1) or m.group(2)) + "***" + ("@" if m.group(1) else ""),
                      str(exc))  # fmt: skip
    return f"{type(exc).__name__}: {msg}"[:300]


class RefreshingIndex(Generic[T]):
    """Dựng lại khi quá `refresh_seconds`; request luôn dùng bản đang có (đổi con trỏ khi bản
    mới xong), không chờ dựng lại; dựng lỗi thì giữ bản cũ, lần get sau thử lại.

    `fingerprint` (S7-D04): hàm rẻ trả "dấu vân tay" dữ liệu nguồn (vd. số tin mở + lần sửa mới
    nhất). Đến hạn mà dấu vân tay không đổi thì KHÔNG dựng lại, chỉ hẹn lần kiểm sau: dựng kho
    tin tốn ~40 giây CPU trên 0,1 CPU, giành CPU với request thật, trong khi tin chỉ đổi sau lượt
    crawl hằng ngày hoặc khi HR đăng tin. Quá `max_age_seconds` thì vẫn dựng lại cho chắc."""

    def __init__(
        self,
        build: Callable[[], T],
        refresh_seconds: int,
        clock: Callable[[], float] = time.monotonic,
        fingerprint: Callable[[], object] | None = None,
        max_age_seconds: int = 24 * 3600,
    ):
        self._build = build
        self._every = refresh_seconds
        self._clock = clock
        self._fingerprint = fingerprint
        self._max_age = max_age_seconds
        self._fp: object = None
        self._built_at = 0.0
        self.skipped = 0  # số lần đến hạn nhưng dữ liệu không đổi (cho /health)
        self._lock = threading.Lock()
        self._index: T | None = None
        self._at = 0.0
        self._building = False
        self.last_error: str | None = None  # lần dựng gần nhất lỗi (đã che mật khẩu), cho /health

    def get(self) -> T:
        if self._index is None:
            with self._lock:
                if self._index is None:
                    fp = self._safe_fingerprint()
                    self._index, self._at = self._build(), self._clock()
                    self._fp, self._built_at = fp, self._at
            return self._index
        if self._clock() - self._at >= self._every:
            self._refresh_in_background()
        return self._index

    def peek(self) -> T | None:
        """Bản đang có, KHÔNG chặn: chưa dựng xong lần đầu → None (API trả 503 engine_warming)
        và bắt đầu dựng ở luồng nền; quá hạn → trả bản cũ và dựng lại ở luồng nền."""
        if self._index is None or self._clock() - self._at >= self._every:
            self._refresh_in_background()
        return self._index

    def _safe_fingerprint(self) -> object:
        """Lỗi khi lấy dấu vân tay → None (coi như đã đổi, dựng lại như cũ)."""
        if self._fingerprint is None:
            return None
        try:
            return self._fingerprint()
        except Exception as exc:  # noqa: BLE001
            log.warning("lấy dấu vân tay kho tin lỗi: %s", safe_error(exc))
            return None

    @property
    def ready(self) -> bool:
        return self._index is not None

    def _refresh_in_background(self) -> None:
        with self._lock:
            if self._building:
                return
            self._building = True

        def run():
            try:
                fp = self._safe_fingerprint()
                fresh = self._clock() - self._built_at < self._max_age
                if self._index is not None and fp is not None and fp == self._fp and fresh:
                    with self._lock:  # dữ liệu không đổi: không dựng lại, hẹn lần kiểm sau
                        self._at = self._clock()
                        self.skipped += 1
                    log.info("kho tin không đổi, bỏ qua dựng lại (%s lần)", self.skipped)
                    return
                index = self._build()
                with self._lock:
                    self._index, self._at = index, self._clock()
                    self._fp, self._built_at = fp, self._at
                    self.last_error = None
            except Exception as exc:  # giữ bản cũ; ghi lỗi để biết vì sao (S4-D09)
                self.last_error = safe_error(exc)
                log.error("dựng lại index lỗi: %s", self.last_error)
                with self._lock:
                    self._at = self._clock()
            finally:
                with self._lock:
                    self._building = False

        threading.Thread(target=run, daemon=True).start()
