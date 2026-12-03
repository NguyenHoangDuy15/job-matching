"""S7-D04: các đường nhanh trong bộ tách từ cho kết quả giống hệt cách cũ (chạy từng ký tự)."""

import random
import unicodedata
from types import SimpleNamespace

import pytest

from retrieval.text import default_matcher
from skillkit.matcher import SkillMatch, SkillMatcher, prepare
from skillkit.sections import fold


def old_prepare(text: str) -> tuple[str, str]:
    cased = " ".join(unicodedata.normalize("NFC", text).split())
    return cased, "".join(ch.lower() if len(ch.lower()) == 1 else ch for ch in cased)


def old_fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower()).replace("đ", "d")
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).split())


CASES = [
    "Kỹ năng: Python, ReactJS, Node.js — làm việc nhóm",
    "ĐẠI HỌC Bách Khoa  \n\t Hà Nội",
    "İstanbul İİ office",  # İ hạ thành 2 ký tự → đường chậm
    "ΟΔΟΣ ΣΟΦΙΑΣ test",  # Σ cuối từ → đường chậm
    "C#, C++, .NET, Go, R&D, go live",
    "",
    "   ",
    "é café Ω Å ẞ ǅ",  # dấu kết hợp, chữ đặc biệt
]


@pytest.mark.parametrize("text", CASES)
def test_prepare_and_fold_match_old(text):
    assert prepare(text) == old_prepare(text)
    assert fold(text) == old_fold(text)
    assert len(prepare(text)[0]) == len(prepare(text)[1])


def test_random_unicode_matches_old():
    rng = random.Random(7)
    pool = "aăâbcdđeêghiklmnoôơpqrstuưvxyAĂÂĐÊÔƠƯ áàảãạ ,.#+/-İΣσςẞΩ0123456789̣́"
    for _ in range(2000):
        text = "".join(rng.choice(pool) for _ in range(rng.randint(0, 60)))
        assert prepare(text) == old_prepare(text)
        assert fold(text) == old_fold(text)


def test_window_matches_full_split():
    """_window chỉ cắt `window` từ sát chỗ khớp: phải bằng cách cũ cắt cả văn bản."""
    lower = "  a  b\tc d\n e f g h i j k l m n o p q r s t u v w x y z  " * 3
    for window in (0, 1, 3, 6, 10, 100):
        fake = SimpleNamespace(_owner={"x": SimpleNamespace(rule=SimpleNamespace(window=window))})
        for start in range(0, len(lower) - 1):
            m = SkillMatch("x", "x", start, start + 1, lower[start])
            before = lower[:start].split()[-window:]
            after = lower[start + 1 :].split()[:window]
            assert SkillMatcher._window(fake, m, lower) == " ".join([*before, "|", *after])


def test_real_matcher_unchanged_on_sample():
    """Kỹ năng nhập nhằng (Go, R, C) vẫn nhận / loại như trước."""
    m = default_matcher()
    assert "golang" in m.skills("Ngôn ngữ: Python, Go, Java")
    assert "golang" not in m.skills("Chuẩn bị go live hệ thống")
