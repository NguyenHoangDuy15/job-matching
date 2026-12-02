"""EN-06 (S6-D04, S6-D05): đánh giá BM25-only / vector-only / hybrid trên tập nhãn EN-04.

Hàm thuần (không DB, không mạng). Giao thức (chốt trước khi đo):

- **Xếp lại tập đã chấm** (condensed list): với mỗi CV, mọi hệ xếp lại CÙNG các tin đã có nhãn
  của CV đó theo điểm của hệ → nDCG@10, P@10. Không đưa tin chưa có nhãn vào Top 10 (xếp toàn kho
  thì Top 10 lẫn tin chưa chấm, và mỗi bộ trọng số khi grid search lại ra tin chưa chấm mới).
- **Chia dev/test theo CV** (không theo cặp), phân tầng theo nhóm nghề rồi nguồn CV (thật r / mẫu f
  / giả lập s), seed cố định: cùng một CV không thể ở cả hai nửa.
- Khoảng tin cậy 95% bootstrap theo CV; so hai hệ bằng kiểm định hoán dấu ghép cặp theo CV.
"""

from __future__ import annotations

import itertools
import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence

from ranking.components import COMPONENTS, RankerConfig, combine
from ranking.metrics import ndcg_at_k

K = 10
RELEVANT = 2  # nhãn ≥ 2 (phù hợp / rất phù hợp, hướng dẫn v1) tính là "liên quan" cho P@10
SYSTEMS = ("bm25", "vector", "hybrid")


# ---- Chỉ số ------------------------------------------------------------------------------
def precision_at_k(ranked: Sequence[int], k: int = K, rel: int = RELEVANT) -> float:
    """Tỷ lệ tin liên quan (nhãn ≥ rel) trong k tin đầu. Pool < k tin: chia cho k (tin thiếu
    tính là không liên quan, như trec_eval) để CV pool nhỏ không được lợi."""
    return round(sum(g >= rel for g in list(ranked)[:k]) / k, 4)


# ---- Điểm của từng hệ trên một cặp ----------------------------------------------------------
def hybrid_score(comps: Mapping[str, float | None], cfg: RankerConfig) -> float:
    """H như production (`combine`: chia lại trọng số khi thiếu thành phần, làm tròn 1 chữ số)."""
    h = combine({c: comps.get(c) for c in COMPONENTS}, cfg).h
    return h if h is not None else -1.0


def system_key(system: str, cfg: RankerConfig | None = None) -> Callable[[Mapping], tuple]:
    """Khóa sắp xếp (tăng dần) của một hệ cho bản ghi thành phần của cặp. Hòa điểm phân định cố
    định: BM25 theo điểm thô rồi job_id; vector theo E thô; hybrid như Top N (H, rồi E, rồi id)."""

    def neg(v):
        return -(v if v is not None else -1.0)

    if system == "bm25":
        return lambda r: (neg(r.get("K")), neg(r.get("bm25")), r["job_id"])
    if system == "vector":
        return lambda r: (neg(r.get("E")), neg(r.get("e_raw")), r["job_id"])
    if system in ("M", "X"):  # chẩn đoán: xếp chỉ bằng một thành phần (hòa: E rồi id)
        return lambda r: (neg(r.get(system)), neg(r.get("E")), r["job_id"])
    if system == "hybrid":
        if cfg is None:
            raise ValueError("hybrid cần RankerConfig (trọng số)")
        return lambda r: (-hybrid_score(r, cfg), neg(r.get("E")), r["job_id"])
    raise ValueError(f"hệ lạ: {system}")


def rank_judged(rows: Iterable[Mapping], key: Callable[[Mapping], tuple]) -> list[Mapping]:
    """Xếp lại các cặp ĐÃ CÓ NHÃN của một CV theo khóa của hệ."""
    return sorted(rows, key=key)


def evaluate_system(
    by_cv: Mapping[str, list[Mapping]],
    gold: Mapping[str, int],
    key: Callable[[Mapping], tuple],
    cvs: Iterable[str],
    k: int = K,
) -> dict[str, dict[str, float | None]]:
    """{cv: {ndcg, p}} cho một hệ trên các CV `cvs`. Thứ tự lý tưởng = mọi tin đã chấm của CV."""
    out = {}
    for cv in cvs:
        rows = [r for r in by_cv.get(cv, []) if r["pair_id"] in gold]
        if not rows:
            continue
        judged = [gold[r["pair_id"]] for r in rows]
        ranked = [gold[r["pair_id"]] for r in rank_judged(rows, key)]
        out[cv] = {"ndcg": ndcg_at_k(ranked, judged, k), "p": precision_at_k(ranked, k)}
    return out


def mean(values: Iterable[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


# ---- Thống kê -------------------------------------------------------------------------------
def bootstrap_ci(
    values: Sequence[float], n: int = 2000, seed: int = 6, alpha: float = 0.05
) -> tuple[float, float] | None:
    """Khoảng tin cậy (1 − alpha) của trung bình, lấy mẫu lại CV có hoàn lại."""
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return None
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(vals) for _ in vals) / len(vals) for _ in range(n))
    lo, hi = means[int(alpha / 2 * n)], means[int((1 - alpha / 2) * n) - 1]
    return round(lo, 4), round(hi, 4)


def paired_test(diffs: Sequence[float], n: int = 20000, seed: int = 6) -> float | None:
    """p hai phía của kiểm định hoán dấu ghép cặp (H0: hai hệ như nhau trên từng CV). ≤ 16 CV
    khác 0: liệt kê đủ 2^n cách đổi dấu; nhiều hơn: lấy mẫu Monte Carlo."""
    d = [x for x in diffs if x is not None and x != 0]
    if not d:
        return 1.0
    obs = abs(sum(d))
    if len(d) <= 16:
        signs = itertools.product((1, -1), repeat=len(d))
        total = hits = 0
        for s in signs:
            total += 1
            hits += abs(sum(a * b for a, b in zip(s, d, strict=True))) >= obs - 1e-12
        return round(hits / total, 4)
    rng = random.Random(seed)
    hits = sum(abs(sum(x if rng.random() < 0.5 else -x for x in d)) >= obs - 1e-12
               for _ in range(n))  # fmt: skip
    return round((hits + 1) / (n + 1), 4)


# ---- Chia dev / test --------------------------------------------------------------------------
def split_cvs(cvs: Mapping[str, Mapping], seed: int = 422) -> dict[str, list[str]]:
    """Chia CV thành dev / test xấp xỉ 50/50, phân tầng theo nhóm nghề (`family`) rồi theo nguồn
    (ký tự đầu mã: r thật, f mẫu, s giả lập). Mỗi nhóm nghề: xáo theo seed, sắp theo nguồn, chia
    xen kẽ; nhóm có số CV lẻ thì nhóm sau bắt đầu từ nửa còn lại để hai nửa cân. Xác định theo
    seed, không phụ thuộc thứ tự đầu vào."""
    by_fam: dict[str, list[str]] = defaultdict(list)
    for cv in sorted(cvs):
        by_fam[str(cvs[cv].get("family") or "")].append(cv)
    rng = random.Random(seed)
    dev, test = [], []
    turn = 0
    for fam in sorted(by_fam, key=lambda f: (-len(by_fam[f]), f)):
        items = by_fam[fam][:]
        rng.shuffle(items)
        items.sort(key=lambda c: c[0])  # sort ổn định: theo nguồn, trong nguồn giữ thứ tự xáo
        for i, cv in enumerate(items):
            (dev if (i + turn) % 2 == 0 else test).append(cv)
        turn += len(items) % 2
    return {"dev": sorted(dev), "test": sorted(test)}


# ---- Phép kiểm phụ trên nhãn người ----------------------------------------------------------
def pairwise_agreement(
    by_cv: Mapping[str, list[Mapping]],
    human: Mapping[str, float],
    key: Callable[[Mapping], tuple],
) -> dict[str, float | int]:
    """Trên các cặp NGƯỜI đã chấm: trong cùng CV, với hai tin người chấm khác mức, hệ có đặt tin
    người chấm cao hơn lên trước không. Trả tỷ lệ đúng và số cặp so sánh."""
    agree = total = 0
    for rows in by_cv.values():
        mine = [r for r in rows if r["pair_id"] in human]
        pos = {r["pair_id"]: i for i, r in enumerate(rank_judged(mine, key))}
        for a, b in itertools.combinations(mine, 2):
            ha, hb = human[a["pair_id"]], human[b["pair_id"]]
            if ha == hb:
                continue
            total += 1
            better, worse = (a, b) if ha > hb else (b, a)
            agree += pos[better["pair_id"]] < pos[worse["pair_id"]]
    return {"accuracy": round(agree / total, 4) if total else None, "pairs": total}


# ---- S6-D05: grid search trọng số (chỉ trên dev) -------------------------------------------
MIN_GAIN = 0.01  # quy tắc cập nhật chốt trước: test nDCG@10 tăng ≥ 0,01 VÀ P@10 không giảm


def weight_grid(step: float = 0.05) -> list[dict[str, float]]:
    """Mọi bộ trọng số K, M, E, X là bội số của `step`, ≥ 0, tổng = 1 (bước 0,05: 1.771 bộ)."""
    n = round(1 / step)
    out = []
    for k in range(n + 1):
        for m in range(n + 1 - k):
            for e in range(n + 1 - k - m):
                x = n - k - m - e
                out.append({"K": round(k * step, 4), "M": round(m * step, 4),
                            "E": round(e * step, 4), "X": round(x * step, 4)})  # fmt: skip
    return out


def score_weights(
    by_cv: Mapping[str, list[Mapping]],
    gold: Mapping[str, int],
    cvs: Sequence[str],
    cfg: RankerConfig,
    weights: Mapping[str, float],
) -> dict:
    """nDCG@10 / P@10 trung bình của hybrid với `weights` (H tính như production) trên `cvs`."""
    import dataclasses

    c = dataclasses.replace(cfg, weights=dict(weights))
    per = evaluate_system(by_cv, gold, system_key("hybrid", c), cvs)
    return {"weights": dict(weights), "ndcg": mean(v["ndcg"] for v in per.values()),
            "p": mean(v["p"] for v in per.values()), "per_cv": per}  # fmt: skip


def l1(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    return round(sum(abs(a[k] - b.get(k, 0.0)) for k in COMPONENTS), 4)


def grid_search(
    by_cv: Mapping[str, list[Mapping]],
    gold: Mapping[str, int],
    dev: Sequence[str],
    cfg: RankerConfig,
    step: float = 0.05,
) -> list[dict]:
    """Chấm mọi bộ trọng số trên `dev`, sắp theo quy tắc chọn chốt trước: nDCG@10 dev cao nhất →
    hòa thì P@10 dev cao hơn → hòa nữa thì gần trọng số hiện tại nhất (L1).
    Phần tử đầu = bộ được chọn."""
    rows = []
    for w in weight_grid(step):
        r = score_weights(by_cv, gold, dev, cfg, w)
        r.pop("per_cv")
        r["l1_from_current"] = l1(w, cfg.weights)
        rows.append(r)
    rows.sort(key=lambda r: (-(r["ndcg"] or 0), -(r["p"] or 0), r["l1_from_current"]))
    return rows


def should_update(before: Mapping, after: Mapping, min_gain: float = MIN_GAIN) -> bool:
    """Quy tắc cập nhật trọng số (chốt trước khi chạy test): nDCG@10 test tăng ≥ `min_gain` và
    P@10 test không giảm."""
    return (after["ndcg"] - before["ndcg"] >= min_gain - 1e-12) and (after["p"] >= before["p"])
