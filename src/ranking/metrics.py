"""Chỉ số xếp hạng dùng chung cho các script đánh giá (S4-D06 eval_match_real, EN-04 gán nhãn)."""

from __future__ import annotations

import math
from collections.abc import Sequence


def dcg(gains: Sequence[float]) -> float:
    """DCG = Σ gain_i / log2(i + 2), i tính từ 0 (gain tuyến tính theo nhãn)."""
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(ranked: Sequence[float], judged: Sequence[float], k: int = 10) -> float | None:
    """nDCG@k: `ranked` = nhãn của k tin hệ thống xếp (theo thứ tự), `judged` = nhãn của MỌI tin
    đã chấm cho CV đó (pool) để dựng thứ tự lý tưởng. None nếu pool không có tin liên quan."""
    ideal = dcg(sorted(judged, reverse=True)[:k])
    return round(dcg(list(ranked)[:k]) / ideal, 4) if ideal > 0 else None
