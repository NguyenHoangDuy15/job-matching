"""Phân vị trên toàn kho tin đang mở, dùng chung cho K (S4-D01) và E (S4-D02).

    P_j = (số tin có điểm < s_j + 0,5 × số tin có điểm = s_j) / N

N là MỌI tin đang mở (không phải tập sau bộ lọc), nên điểm cùng thang khi đổi bộ lọc, khi chấm
1 JD và phía HR (proposal mục 4).
"""

from __future__ import annotations

import numpy as np


def percentile_rank(scores: np.ndarray, *, zero_is_zero: bool = False) -> np.ndarray:
    """Phân vị (0–1) của từng điểm trong chính mảng đó. `zero_is_zero`: điểm ≤ 0 → 0 (K: tin
    không khớp từ nào không được nhận "phân vị giữa" của nhóm điểm 0)."""
    n = len(scores)
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    ordered = np.sort(scores)
    below = np.searchsorted(ordered, scores, side="left")
    at_or_below = np.searchsorted(ordered, scores, side="right")
    p = (below + 0.5 * (at_or_below - below)) / n
    if zero_is_zero:
        p[scores <= 0] = 0.0
    return p


def percentile_of(
    value: float, scores: np.ndarray, *, zero_is_zero: bool = False, rel_tol: float = 1e-5
) -> float:
    """Phân vị (0–1) của MỘT điểm ngoài kho so với `scores` của kho, theo cùng công thức với
    `percentile_rank` như thể điểm đó được chèn vào kho (S5-D01: JD dán / tải file). Một tin
    vốn đã ở trong kho lệch tối đa 1/(n+1) so với phân vị của nó trong kho.

    Hòa điểm so có dung sai `rel_tol`: kho lưu float32 (bm25s, pgvector), điểm tính lại là
    float64 nên lệch ở chữ số cuối; so bằng tuyệt đối sẽ không nhận ra hòa và phân vị lệch xa
    khi nhiều tin cùng điểm (test bắt được: lệch 0,17 với 14 tin hòa)."""
    n = len(scores)
    if zero_is_zero and value <= 0:
        return 0.0
    if n == 0:
        return 0.5
    tol = rel_tol * max(1.0, abs(float(value)))
    s = np.asarray(scores, dtype=np.float64)
    below = int(np.count_nonzero(s < value - tol))
    ties = int(np.count_nonzero(np.abs(s - value) <= tol))
    return (below + 0.5 * (ties + 1)) / (n + 1)
