"""S6-D06: worker chạy chồng vector hóa lô trước với đọc lô sau; kiểm PII của bộ kiểm thử lô."""

from __future__ import annotations

import time

from embedding.embedder import EmbedderError, FakeEmbedder
from tests.unit.test_cv_batch_s6d03 import VecStore, _fill, _parse_varied, _worker
from tests.unit.test_cv_batch_worker import InMemoryStorage


class SlowEmbedder(FakeEmbedder):
    def __init__(self, delay: float, fail_on: int | None = None) -> None:
        self.delay, self.fail_on, self.calls = delay, fail_on, 0

    def embed(self, texts):
        self.calls += 1
        time.sleep(self.delay)
        if self.fail_on == self.calls:
            raise EmbedderError("quota")
        return super().embed(texts)


def slow_parse(data, **kw):
    time.sleep(0.05)
    return _parse_varied(data, **kw)


def _run(pipeline: bool, emb, n: int = 12, max_messages=None):
    store, storage = VecStore(), InMemoryStorage()
    ids = _fill(store, storage, n)
    w = _worker(store, storage, emb, parse_fn=slow_parse, batch_size=4, pipeline=pipeline)
    t = time.perf_counter()
    s = w.run_until_empty(max_messages=max_messages)
    return s, store, ids, time.perf_counter() - t


def test_pipeline_overlaps_embedding_with_next_parse():
    seq, _, _, t_seq = _run(False, SlowEmbedder(0.2))
    pipe, store, ids, t_pipe = _run(True, SlowEmbedder(0.2))
    assert seq.parsed == pipe.parsed == 12
    # 3 lô × (đọc 4×0,05 + vector 0,2): tuần tự ≈ 1,2 s; chồng nhau bớt ≈ 2 lần đọc lô
    assert t_pipe < t_seq - 0.25, (t_seq, t_pipe)
    for cv_id in ids:  # vector vẫn về đúng đoạn, đúng CV
        texts = [c.content for c in store.cvs[cv_id].chunks]
        assert store.vectors[cv_id] == FakeEmbedder().embed(texts)


def test_pipeline_same_outcomes_and_order_as_sequential():
    a, _, _, _ = _run(False, FakeEmbedder())
    b, _, _, _ = _run(True, FakeEmbedder())
    assert [(o.msg_id, o.status) for o in a.outcomes] == [(o.msg_id, o.status) for o in b.outcomes]


def test_pipeline_embed_error_retries_only_that_lot():
    s, store, ids, _ = _run(True, SlowEmbedder(0.0, fail_on=2))  # lô thứ 2 lỗi model
    st = [o.status for o in s.outcomes]
    assert st.count("parsed") == 8 and st.count("retry") == 4
    assert all(store.cvs[i].record.parse_status == "queued" for i in ids[4:8])


def test_pipeline_respects_max_messages():
    s, _, _, _ = _run(True, FakeEmbedder(), n=12, max_messages=6)
    assert s.processed == 6


def test_pii_leak_check_catches_every_kind():
    """Phép kiểm của scripts/qa_cv_batch.py phải bắt được PII (có dấu, không dấu, SĐT viết liền)."""
    from scripts.qa_cv_batch import pii_leaks

    pii = {"name": "Nguyễn Thu Hà", "email": "ha.01@example.com", "phone": "0912 000 301",
           "dob": "12/05/1998", "address": "Số 3 ngõ 45 phường Dịch Vọng",
           "linkedin": "linkedin.com/in/ha-01"}  # fmt: skip
    raw = ("NGUYEN THU HA · ha.01@example.com · 0912000301 · 12/05/1998 · ngõ 45 · "
           "linkedin.com/in/ha-01")  # fmt: skip
    assert set(pii_leaks(pii, raw)) == {"name", "email", "phone", "dob", "address", "linkedin"}
    assert pii_leaks(pii, "[TÊN] · [EMAIL] · [SĐT] · Kỹ năng: Python, SQL") == []


def test_ambiguous_skill_alone_on_a_skills_line_is_accepted():
    """Lỗi S6-D06 tìm ra: CV 2 cột ghi mỗi kỹ năng một dòng → "Dart", "Excel" (từ nhập nhằng cần
    ngữ cảnh) bị bỏ. Trong mục Kỹ năng, một dòng là một mục danh sách: nhận khi chiếm cả dòng."""
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.matcher import SkillMatcher
    from skillkit.taxonomy import load_taxonomy

    m = SkillMatcher(load_taxonomy(SKILLS_YAML))
    ids = lambda t: [x.skill_id for x in m.find_item(t)]  # noqa: E731
    assert ids("Dart") == ["dart"] and ids("- Excel") == ["excel"] and ids("Excel.") == ["excel"]
    assert ids("dart") == []  # sai dạng chữ bắt buộc (rule.forms)
    assert ids("Chơi phi tiêu Dart cuối tuần") == []  # không chiếm cả dòng: vẫn cần ngữ cảnh
    assert m.find("Dart") == []  # ngoài mục Kỹ năng: giữ nguyên hành vi cũ


def test_profile_reads_one_skill_per_line_skills_section():
    from datetime import date

    from cvparser.profile import build_profile
    from cvparser.sections import split_sections

    text = (
        "Lập trình viên Mobile\nKINH NGHIỆM LÀM VIỆC\nCông ty A | 01/2022 – nay\n"
        "- Phát triển ứng dụng bằng Flutter\nKỸ NĂNG\nFlutter\nDart\nFirebase\nExcel\n"
    )
    prof = build_profile(text, split_sections(text), as_of=date(2026, 12, 8))
    got = {s.skill_id for s in prof.skills}
    assert {"flutter", "dart", "firebase", "excel"} <= got
