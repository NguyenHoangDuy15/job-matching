"""S4-D06: tính độ đúng Top 10 từ phiếu chủ CV chấm."""

from scripts.eval_match_real import score


def _rows(cv, gains, reason=""):
    return [{"cv": cv, "rank": str(i), "danh_gia": str(g), "ly_do": reason if g == 0 else ""}
            for i, g in enumerate(gains, 1)]  # fmt: skip


def test_score_precision_ndcg_and_reasons():
    rows = _rows("cvr01", [2, 2, 1, 0, 0, 2, 1, 1, 0, 0], "sai nghề") + _rows("cvr05", [0] * 10)
    rows.append({"cv": "cvr06", "rank": "1", "danh_gia": "", "ly_do": ""})  # chưa chấm: bỏ qua
    res = score(rows)
    a = res["per_cv"]["cvr01"]
    assert (a["p_at_5"], a["p_at_10"], a["phu_hop_at_10"], a["top1_phu_hop"]) == (0.6, 0.6, 3, True)
    assert 0 < a["ndcg_at_10"] < 1
    assert res["per_cv"]["cvr05"]["ndcg_at_10"] == 0.0
    assert res["so_cv"] == 2 and res["top1_phu_hop"] == 1
    assert res["ly_do_sai"] == {"sai nghề": 4}  # cvr05 không ghi lý do
