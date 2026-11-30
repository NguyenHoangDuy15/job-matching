"""EN-04 / S4-D08: gộp nguồn, xáo cặp, chia việc, trang gán nhãn không lộ nguồn, kappa, merge."""

import json

from retrieval.bm25 import JobDoc
from scripts.build_label_pool import (
    assign,
    cohen_kappa,
    jd_text,
    make_pairs,
    merge_labels,
    merge_sources,
    render_html,
)


def test_merge_sources_keeps_rank_per_source():
    m = merge_sources({"bm25": [5, 7], "vector": [7, 9], "hybrid": [7]})
    assert m == {5: {"bm25": 1}, 7: {"bm25": 2, "vector": 1, "hybrid": 1}, 9: {"vector": 2}}


def test_make_pairs_is_deterministic_and_shuffled():
    per_cv = {f"r{i:02d}": {j: {"bm25": 1} for j in range(10)} for i in range(3)}
    a, b = make_pairs(per_cv), make_pairs(per_cv)
    assert [p["pair_id"] for p in a] == [p["pair_id"] for p in b]
    assert len(a) == 30 and len({p["pair_id"] for p in a}) == 30
    assert [p["cv"] for p in a] != sorted(p["cv"] for p in a)  # không theo CV, đã xáo


def test_assign_whole_cv_per_person_plus_overlap():
    per_cv = {f"c{i}": {j: {"vector": 1} for j in range(10)} for i in range(6)}
    pairs = make_pairs(per_cv)
    plan = assign(pairs, ["duy", "tung", "thinh"], overlap=0.1)
    all_ids = {p["pair_id"] for p in pairs}
    assert set().union(*map(set, plan.values())) == all_ids  # không sót cặp
    assert sum(len(v) for v in plan.values()) == 60 + 6  # 10% chấm chồng
    for ids in plan.values():
        assert len(ids) == len(set(ids))  # không giao trùng cho cùng người


def test_html_hides_sources_and_escapes_script_end():
    pool = {
        "pairs": [{"pair_id": "r01-1", "cv": "r01", "job_id": 1,
                   "sources": {"hybrid": 1, "bm25": 3}}],
        "cvs": {"r01": {"text": "CV </script><b>x", "title": "Dev", "years_exp": 2}},
        "jobs": {"1": {"title": "Backend", "text": "Java", "provinces": []}},
    }  # fmt: skip
    page = render_html("duy", pool, ["r01-1"], "hướng dẫn")
    assert '"sources"' not in page and '"bm25"' not in page
    data = page.split('type="application/json">')[1].split("</script>")[0]
    assert json.loads(data)["cvs"]["r01"]["text"] == "CV </script><b>x"


def test_kappa_perfect_chance_and_weighted():
    assert cohen_kappa([0, 1, 2, 3], [0, 1, 2, 3]) == 1.0
    assert cohen_kappa([], []) is None
    k = cohen_kappa([0, 1, 2, 3, 3], [0, 1, 2, 2, 3])
    kq = cohen_kappa([0, 1, 2, 3, 3], [0, 1, 2, 2, 3], "quadratic")
    assert 0 < k < kq < 1  # lệch 1 bậc bị phạt nhẹ hơn khi có trọng số


def test_merge_latest_label_wins_and_gold_takes_lower():
    rows = [
        {"pair_id": "a", "annotator": "duy", "label": 3, "ts": "1"},
        {"pair_id": "a", "annotator": "duy", "label": 2, "ts": "2"},  # sửa lại: lấy bản mới
        {"pair_id": "a", "annotator": "tung", "label": 1, "ts": "3"},
        {"pair_id": "b", "annotator": "thinh", "label": 0, "ts": "4"},
        {"pair_id": "zzz", "annotator": "duy", "label": 3, "ts": "5"},  # không thuộc pool
    ]
    res = merge_labels(rows, {"a", "b", "c", "d"})
    assert (res["pairs_labeled"], res["pct"], res["overlap_pairs"]) == (2, 50.0, 1)
    assert res["gold"] == {"a": 1, "b": 0}
    assert res["per_annotator"] == {"duy": 1, "thinh": 1, "tung": 1}


def test_jd_text_sections_then_fallback():
    assert jd_text(JobDoc(1, "T", "Java", None, "Làm API")).startswith("## Yêu cầu\nJava")
    assert jd_text(JobDoc(2, "T", jd_text="Toàn văn")) == "Toàn văn"
