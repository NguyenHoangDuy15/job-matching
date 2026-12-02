"""EN-04 / S4-D08: gộp nguồn, xáo cặp, chia việc, trang gán nhãn không lộ nguồn, kappa, merge."""

import json

from ranking.metrics import dcg, ndcg_at_k
from retrieval.bm25 import JobDoc
from scripts.build_label_pool import (
    agreement,
    assign,
    audit_sample,
    cohen_kappa,
    drop_fast,
    evaluate,
    jd_text,
    make_pairs,
    merge_labels,
    merge_sources,
    overlap_ids,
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


# ---- S5-D08 ---------------------------------------------------------------------------
def test_assign_overlap_first_then_whole_cv_blocks():
    """Cặp chấm chồng lên đầu (có kappa sớm); phần còn lại liền khối theo CV (dừng ở 50% vẫn có
    CV chấm đủ để tính nDCG@10)."""
    per_cv = {f"c{i}": {j: {"vector": 1} for j in range(10)} for i in range(6)}
    pairs = make_pairs(per_cv)
    cv_of = {p["pair_id"]: p["cv"] for p in pairs}
    plan = assign(pairs, ["duy", "tung", "thinh"], overlap=0.1)
    owner_cvs = {}
    for who, ids in plan.items():
        cvs = [cv_of[pid] for pid in ids]
        own = [c for c in cvs if cvs.count(c) == 10]  # CV của chính người đó: đủ 10 cặp
        n_extra = len(ids) - len(own)
        assert all(cvs.count(c) < 10 for c in cvs[:n_extra])  # chấm chồng đứng trước
        blocks = [c for k, c in enumerate(cvs[n_extra:]) if k == 0 or c != cvs[n_extra + k - 1]]
        assert len(blocks) == len(set(blocks))  # mỗi CV một khối liền
        owner_cvs[who] = set(own)
    assert set().union(*owner_cvs.values()) == set(per_cv)


def test_merge_validates_input_and_reports_disagreements():
    rows = [
        {"pair_id": "a", "annotator": "duy", "label": 3, "ts": "1", "ms": 9000},
        {
            "pair_id": "a",
            "annotator": "tung",
            "label": 0,
            "ts": "2",
            "ms": 1200,
        },  # lệch 3 bậc, nhanh
        {"pair_id": "b", "annotator": "duy", "label": 2, "ts": "3"},
        {"pair_id": "b", "annotator": "tung", "label": 2, "ts": "4"},
        {"pair_id": "c", "annotator": "duy", "label": 5, "ts": "5"},  # nhãn lạ
        {"pair_id": "c", "label": 1, "ts": "6"},  # thiếu người
        {"pair_id": "x", "annotator": "duy", "label": 1, "ts": "7"},  # ngoài pool
    ]
    cv_of = {"a": "r01", "b": "r01", "c": "r02"}
    res = merge_labels(rows, set(cv_of), cv_of)
    assert res["issues"] == {"nhan_ngoai_0_3": 1, "thieu_nguoi_gan": 1, "cap_khong_thuoc_pool": 1}
    assert res["fast_labels"] == 1
    assert res["disagree_2plus"] == [{"pair_id": "a", "duy": 3, "tung": 0}]
    assert res["kappa_by_pair"]["duy–tung"]["n"] == 2
    assert res["cvs_complete"] == ["r01"]  # r02 còn cặp c chưa có nhãn hợp lệ
    assert res["gold"] == {"a": 0, "b": 2}  # bất đồng lấy nhãn thấp (quy tắc 1)


def test_ndcg_metric():
    assert dcg([3, 2, 0]) == 3 + 2 / 1.584962500721156
    assert ndcg_at_k([3, 2, 1], [1, 2, 3]) == 1.0
    assert ndcg_at_k([0, 0], [0, 0, 0]) is None  # pool không có tin liên quan
    assert 0 < ndcg_at_k([1, 3], [3, 1]) < 1


def test_evaluate_ndcg_per_source():
    pool = [  # 1 CV, 3 tin; BM25 xếp đúng thứ tự lý tưởng, vector xếp ngược
        {"pair_id": "r01-1", "cv": "r01", "job_id": 1, "sources": {"bm25": 1, "vector": 3}},
        {"pair_id": "r01-2", "cv": "r01", "job_id": 2, "sources": {"bm25": 2, "vector": 2}},
        {"pair_id": "r01-3", "cv": "r01", "job_id": 3, "sources": {"bm25": 3, "vector": 1,
                                                                    "hybrid": 1}},
        {"pair_id": "r02-1", "cv": "r02", "job_id": 1, "sources": {"bm25": 1}},  # CV chưa đủ
    ]  # fmt: skip
    gold = {"r01-1": 3, "r01-2": 2, "r01-3": 0}
    res = evaluate(pool, gold, ["r01"])
    s = res["summary"]
    assert s["bm25"]["ndcg_at_10"] == 1.0 and s["vector"]["ndcg_at_10"] < 1.0
    assert s["hybrid"]["ndcg_at_10"] == 0.0 and s["hybrid"]["good_share"] == 0.0
    assert s["bm25"]["good_share"] == round(2 / 3, 3) and set(res["per_cv"]) == {"r01"}


def test_overlap_and_audit_sample_are_disjoint_and_grouped_by_cv():
    per_cv = {f"c{i}": {j: {"vector": 1} for j in range(10)} for i in range(6)}
    pairs = make_pairs(per_cv)
    plan = assign(pairs, ["duy", "tung", "thinh"], overlap=0.1)
    ov = overlap_ids(pairs, plan)
    assert len(ov) == 6 and len(set(ov)) == 6
    audit = audit_sample(pairs, set(ov), n=12)
    assert len(audit) == 12 and not set(audit) & set(ov)
    assert audit == audit_sample(pairs, set(ov), n=12)  # ổn định theo seed
    cvs = [pid.split("-")[0] for pid in audit]
    assert all(cvs.index(c) == i or cvs[i - 1] == c for i, c in enumerate(cvs))  # gom theo CV


def test_agreement_human_pairs_and_vs_claude():
    rows = [
        {"pair_id": "a", "annotator": "tung_chong", "label": 3, "ts": "1"},
        {"pair_id": "a", "annotator": "tung_chong", "label": 2, "ts": "2"},  # sửa: lấy bản mới
        {"pair_id": "b", "annotator": "tung_chong", "label": 0, "ts": "1"},
        {"pair_id": "a", "annotator": "thinh_chong", "label": 2, "ts": "1"},
        {"pair_id": "b", "annotator": "thinh_chong", "label": 2, "ts": "1"},
        {"pair_id": "c", "annotator": "duy_kiem", "label": 9, "ts": "1"},  # nhãn lạ: bỏ
    ]
    res = agreement(rows, {"a": 3, "b": 1})
    hh = res["human_human"]["thinh_chong–tung_chong"]
    assert (hh["n"], hh["exact"], hh["disagree_2plus"]) == (2, 0.5, ["b"])
    hc = res["human_claude"]["tung_chong"]
    assert (hc["n"], hc["mean_diff"]) == (2, -1.0)  # Claude chấm cao hơn 1 bậc
    assert "duy_kiem" not in res["labels"]


def test_drop_fast_removes_unread_labels_and_counts_per_person():
    rows = [
        {"pair_id": "a", "annotator": "tung_chong", "label": 2, "ms": 180},
        {"pair_id": "b", "annotator": "tung_chong", "label": 3, "ms": 12000},
        {"pair_id": "a", "annotator": "thinh_chong", "label": 1},  # không có ms: giữ
    ]
    kept, dropped = drop_fast(rows)
    assert [r["pair_id"] for r in kept] == ["b", "a"]
    assert dropped == {"tung_chong": 1}
