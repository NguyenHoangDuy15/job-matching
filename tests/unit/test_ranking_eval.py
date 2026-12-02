"""EN-06 / S6-D04: giao thức đánh giá BM25 / vector / hybrid trên tập nhãn (hàm thuần)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
import yaml

from eval.ranking_eval import (
    bootstrap_ci,
    evaluate_system,
    hybrid_score,
    mean,
    paired_test,
    pairwise_agreement,
    precision_at_k,
    split_cvs,
    system_key,
)
from ranking.components import combine, load_ranker_config

CFG = load_ranker_config()


def _row(pid, job, k=None, m=None, e=None, x=None, bm25=None, e_raw=None):
    return {"pair_id": pid, "job_id": job, "K": k, "M": m, "E": e, "X": x, "bm25": bm25,
            "e_raw": e_raw}  # fmt: skip


def test_precision_counts_label_ge_2_and_divides_by_k():
    assert precision_at_k([3, 2, 1, 0]) == 0.2  # pool 4 tin: tin thiếu tính không liên quan
    assert precision_at_k([2] * 12) == 1.0
    assert precision_at_k([1, 1, 3], k=3) == round(1 / 3, 4)


def test_hybrid_score_equals_production_combine_including_missing_components():
    r = _row("a", 1, k=0.9, m=None, e=0.4, x=1.0)  # JD không có kỹ năng: M thiếu
    assert hybrid_score(r, CFG) == combine({"K": 0.9, "M": None, "E": 0.4, "X": 1.0}, CFG).h
    assert hybrid_score(_row("b", 2), CFG) == -1.0  # không thành phần nào: xuống cuối


def test_systems_rank_by_their_own_signal_with_deterministic_ties():
    rows = [_row("a", 3, k=0.2, m=1, e=0.9, x=1, bm25=1), _row("b", 1, k=0.9, m=0, e=0.1, x=1,
            bm25=9), _row("c", 2, k=0.9, m=0, e=0.1, x=1, bm25=9)]  # fmt: skip
    order = lambda s, cfg=None: [r["pair_id"] for r in sorted(rows, key=system_key(s, cfg))]  # noqa: E731
    assert order("bm25") == ["b", "c", "a"]  # hòa K và BM25 thô → job_id
    assert order("vector") == ["a", "b", "c"]
    only_m = dataclasses.replace(CFG, weights={"K": 0, "M": 1, "E": 0, "X": 0})
    assert order("hybrid", only_m)[0] == "a"
    with pytest.raises(ValueError):
        system_key("hybrid")


def test_evaluate_condensed_list_uses_only_judged_pairs():
    by_cv = {"r01": [_row("r01-1", 1, e=0.9), _row("r01-2", 2, e=0.5), _row("r01-3", 3, e=0.1),
                     _row("r01-9", 9, e=1.0)]}  # fmt: skip
    gold = {"r01-1": 3, "r01-2": 2, "r01-3": 0}  # r01-9 chưa có nhãn: không vào Top 10
    res = evaluate_system(by_cv, gold, system_key("vector"), ["r01"])
    assert res["r01"]["ndcg"] == 1.0 and res["r01"]["p"] == 0.2
    worst = evaluate_system(by_cv, gold, lambda r: -(r["E"] or 0) * -1, ["r01"])  # xếp ngược
    assert worst["r01"]["ndcg"] < 1.0


def test_bootstrap_and_paired_test():
    lo, hi = bootstrap_ci([0.5, 0.6, 0.7, 0.8])
    assert 0.5 <= lo <= mean([0.5, 0.6, 0.7, 0.8]) <= hi <= 0.8
    assert bootstrap_ci([0.5]) is None
    assert paired_test([0.1] * 10) == round(2 / 1024, 4)  # mọi CV cùng chiều: p = 2 / 2^10
    assert paired_test([0.1, -0.1]) == 1.0
    assert paired_test([0.0, 0.0]) == 1.0
    assert paired_test([0.05] * 20) < 0.001  # > 16 CV: Monte Carlo


def test_split_is_disjoint_stratified_and_deterministic():
    fams = ["backend", "backend", "data_ai", "other", "other", "qa", "frontend", "data_ai",
            "other", "backend"]  # fmt: skip
    cvs = {f"{s}{i:02d}": {"family": fams[i - 1]} for s in "rfs" for i in range(1, 11)}
    a, b = split_cvs(cvs), split_cvs(dict(reversed(list(cvs.items()))))
    assert a == b  # không phụ thuộc thứ tự đầu vào
    assert not set(a["dev"]) & set(a["test"]) and len(a["dev"]) + len(a["test"]) == 30
    assert abs(len(a["dev"]) - len(a["test"])) <= 1
    for fam in set(fams):
        n = [sum(cvs[c]["family"] == fam for c in a[h]) for h in ("dev", "test")]
        assert abs(n[0] - n[1]) <= 1, fam  # mỗi nhóm nghề chia đều
    assert split_cvs(cvs, seed=1) != a  # seed khác → chia khác


def test_committed_split_has_30_cvs_balanced_by_source():
    path = Path(__file__).resolve().parents[2] / "config" / "en06_split.yaml"
    s = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert len(s["dev"]) == len(s["test"]) == 15 and not set(s["dev"]) & set(s["test"])
    for half in ("dev", "test"):
        assert sorted(c[0] for c in s[half]) == sorted("fffffrrrrrsssss")


def test_pairwise_agreement_with_human_labels():
    by_cv = {"r01": [_row("a", 1, e=0.9), _row("b", 2, e=0.5), _row("c", 3, e=0.1)]}
    human = {"a": 3, "b": 1, "c": 1}  # b, c cùng mức: không so
    res = pairwise_agreement(by_cv, human, system_key("vector"))
    assert res == {"accuracy": 1.0, "pairs": 2}
    rev = pairwise_agreement(by_cv, human, lambda r: r["E"])  # xếp ngược
    assert rev["accuracy"] == 0.0


# ---- S6-D05: grid search --------------------------------------------------------------------
def test_weight_grid_is_full_simplex():
    from eval.ranking_eval import weight_grid

    g = weight_grid(0.05)
    assert len(g) == 1771  # C(23, 3): K + M + E + X = 20 bước, mỗi trọng số ≥ 0
    assert all(abs(sum(w.values()) - 1) < 1e-9 and min(w.values()) >= 0 for w in g)
    assert len({tuple(sorted(w.items())) for w in g}) == len(g)
    assert len(weight_grid(0.25)) == 35


def test_grid_search_picks_best_on_dev_only_with_preregistered_tiebreak():
    from eval.ranking_eval import grid_search

    # dev: E xếp đúng, M xếp ngược → bộ tốt nhất không có M
    dev_rows = [_row("d-1", 1, k=0.5, m=0.0, e=0.9, x=1), _row("d-2", 2, k=0.5, m=1.0, e=0.1, x=1)]
    # test: ngược lại (để chắc grid search KHÔNG nhìn test)
    test_rows = [_row("t-1", 3, k=0.5, m=1.0, e=0.1, x=1), _row("t-2", 4, k=0.5, m=0.0, e=0.9, x=1)]
    by_cv = {"r01": dev_rows, "r02": test_rows}
    gold = {"d-1": 3, "d-2": 0, "t-1": 3, "t-2": 0}
    rows = grid_search(by_cv, gold, ["r01"], CFG, step=0.25)
    best = rows[0]
    assert best["ndcg"] == 1.0 and best["weights"]["E"] > best["weights"]["M"]
    tied = [r for r in rows if r["ndcg"] == best["ndcg"] and r["p"] == best["p"]]
    assert best["l1_from_current"] == min(
        r["l1_from_current"] for r in tied
    )  # hòa → gần v hiện tại


def test_should_update_rule():
    from eval.ranking_eval import should_update

    before = {"ndcg": 0.70, "p": 0.60}
    assert should_update(before, {"ndcg": 0.71, "p": 0.60})  # đúng ngưỡng 0,01, P@10 giữ
    assert not should_update(before, {"ndcg": 0.709, "p": 0.70})  # tăng chưa đủ 0,01
    assert not should_update(before, {"ndcg": 0.80, "p": 0.59})  # P@10 giảm


def test_report_svg_is_valid_and_has_four_systems():
    """S6-D08: hình của báo cáo (docs/eval/img) là SVG hợp lệ, đủ 4 hệ, số thập phân dấu phẩy."""
    import xml.etree.ElementTree as ET

    from scripts.eval_en06 import REPORT_SYSTEMS, render_svg

    t = {
        s: {"ndcg": 0.7 + i / 50, "ndcg_ci": (0.65, 0.85)}
        for i, (s, _) in enumerate(REPORT_SYSTEMS)
    }
    svg = render_svg(t)
    root = ET.fromstring(svg)
    texts = [e.text for e in root.iter("{http://www.w3.org/2000/svg}text")]
    assert all(name in texts for _, name in REPORT_SYSTEMS)
    assert "0,700" in texts and len(list(root.iter("{http://www.w3.org/2000/svg}circle"))) == 4
