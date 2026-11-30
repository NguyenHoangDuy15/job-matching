"""K · điểm Từ khóa (S4-D01, US-16): BM25 trong bộ nhớ (bm25s) trên tin đang mở.

    index = KeywordIndex.build(load_open_jobs(conn))
    result = index.score(query_from_profile(cv_profile))   # None nếu CV không có gì để hỏi
    result.k_of(job_id)                                     # 0–1, phân vị trên toàn kho
    index.top_k(result, 100, allowed_ids)                   # S4-D04: top 100 theo BM25

K_j = (số tin có điểm < s_j + 0,5 × số tin có điểm = s_j) / N, với N = MỌI tin đang mở (không
phải tập sau bộ lọc), nên K cùng thang khi đổi bộ lọc, khi chấm 1 JD và khi chấm phía HR.
Tin không khớp từ nào (s_j = 0) có K = 0, không nhận "phân vị giữa" của nhóm điểm 0.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import bm25s
import numpy as np

from ranking.percentile import percentile_rank
from ranking.refresh import RefreshingIndex  # noqa: F401 (dùng lại ở API)
from retrieval.text import Analyzer, KeywordConfig, skill_token


@dataclass(frozen=True)
class JobDoc:
    id: int
    title: str | None = None
    requirements: str | None = None
    preferred: str | None = None
    description: str | None = None
    jd_text: str | None = None  # dùng khi tin chưa tách được section


def job_tokens(doc: JobDoc, analyzer: Analyzer) -> list[str]:
    """Trọng số trường = số lần lặp token (bm25s không có BM25F). Quyền lợi không đưa vào."""
    w = analyzer.cfg.field_weights
    fields = {
        "title": doc.title,
        "requirements": doc.requirements,
        "preferred": doc.preferred,
        "description": doc.description,
    }
    if not any(fields[f] for f in ("requirements", "preferred", "description")):
        fields["description"] = doc.jd_text
    out: list[str] = []
    for name, text in fields.items():
        out += analyzer.tokens(text) * w.get(name, 1)
    return out


def query_from_profile(profile, analyzer: Analyzer | None = None) -> list[str]:
    """Hồ sơ CV (cvparser.profile.CvProfile) → token truy vấn: kỹ năng (strong ×2, listed ×1)
    + chức danh mong muốn ×2. Rỗng nếu CV không có kỹ năng lẫn chức danh."""
    analyzer = analyzer or Analyzer()
    w = analyzer.cfg.query_weights
    data = profile if isinstance(profile, dict) else profile.model_dump()  # dict từ parse_cv
    out: list[str] = []
    for s in data.get("skills") or []:
        out += [skill_token(s["skill_id"])] * w.get(s.get("evidence_level"), 1)
    if data.get("target_title"):
        out += analyzer.tokens(data["target_title"]) * w.get("target_title", 1)
    return out


def percentile_k(scores: np.ndarray) -> np.ndarray:
    """Phân vị (0–1) trên toàn kho; điểm ≤ 0 → 0."""
    return percentile_rank(scores, zero_is_zero=True)


@dataclass(frozen=True)
class KeywordResult:
    ids: np.ndarray  # id tin, cùng thứ tự với scores / k
    scores: np.ndarray  # điểm BM25 thô
    k: np.ndarray  # phân vị toàn kho, 0–1
    _pos: dict[int, int]

    def k_of(self, job_id: int) -> float | None:
        i = self._pos.get(job_id)
        return None if i is None else float(self.k[i])

    def as_dict(self) -> dict[int, float]:
        return {int(i): float(v) for i, v in zip(self.ids, self.k, strict=True)}


class KeywordIndex:
    def __init__(self, ids: Sequence[int], corpus: list[list[str]], cfg: KeywordConfig):
        self.ids = np.asarray(ids, dtype=np.int64)
        self._pos = {int(j): i for i, j in enumerate(self.ids)}
        self.cfg = cfg
        self._bm25 = bm25s.BM25(k1=cfg.k1, b=cfg.b, method=cfg.method)
        if corpus:
            # Tin không có token nào vẫn giữ chỗ (điểm 0) để vị trí khớp với ids.
            self._bm25.index([t or [""] for t in corpus], show_progress=False)
        self._vocab = set(getattr(self._bm25, "vocab_dict", {}) or {}) - {""}
        # Thống kê kho để chấm một văn bản NGOÀI kho bằng đúng công thức bm25s (S5-D01).
        docs = [t or [""] for t in corpus]
        self._n = len(docs)
        self._avgdl = (sum(len(t) for t in docs) / len(docs)) if docs else 1.0
        self._df: dict[str, int] = {}
        for toks in docs:
            for t in set(toks):
                self._df[t] = self._df.get(t, 0) + 1
        self.built_at = time.time()

    @classmethod
    def build(cls, docs: Iterable[JobDoc], analyzer: Analyzer | None = None) -> KeywordIndex:
        analyzer = analyzer or Analyzer()
        docs = list(docs)
        return cls([d.id for d in docs], [job_tokens(d, analyzer) for d in docs], analyzer.cfg)

    def __len__(self) -> int:
        return len(self.ids)

    def raw_scores(self, query: list[str]) -> np.ndarray:
        known = [t for t in query if t in self._vocab]
        if not known:  # bm25s lỗi với truy vấn rỗng
            return np.zeros(len(self.ids), dtype=np.float32)
        return np.asarray(self._bm25.get_scores(known), dtype=np.float32)

    def external_raw(self, query: list[str], doc_tokens: list[str]) -> float:
        """Điểm BM25 thô của một văn bản NGOÀI kho cho `query`, dùng IDF và độ dài trung bình của
        kho (cùng biến thể bm25s). Đưa token của một tin trong kho vào đây ra đúng điểm của tin
        đó trong `raw_scores` (test). Từ truy vấn không có trong kho bị bỏ như `raw_scores`."""
        from bm25s.scoring import _select_idf_scorer, _select_tfc_scorer

        known = [t for t in query if t in self._vocab]
        if not known or not doc_tokens:
            return 0.0
        idf_fn, tfc_fn = _select_idf_scorer(self.cfg.method), _select_tfc_scorer(self.cfg.method)
        tf: dict[str, int] = {}
        for t in doc_tokens:
            tf[t] = tf.get(t, 0) + 1
        total = 0.0
        for t in known:  # từ lặp trong truy vấn = trọng số, cộng nhiều lần như bm25s
            f = tf.get(t, 0)
            if f:
                tfc = tfc_fn(f, len(doc_tokens), self._avgdl, self.cfg.k1, self.cfg.b, None)
                total += idf_fn(self._df[t], self._n) * tfc
        return float(total)

    def score(self, query: list[str]) -> KeywordResult | None:
        """K của mọi tin cho một truy vấn. None nếu truy vấn rỗng (K không xác định → S4-D03
        chia lại trọng số)."""
        if not query:
            return None
        scores = self.raw_scores(query)
        return KeywordResult(self.ids, scores, percentile_k(scores), self._pos)

    def top_k(
        self, result: KeywordResult, k: int = 100, allowed: set[int] | None = None
    ) -> list[tuple[int, float]]:
        """(id, điểm BM25) cao nhất, chỉ trong `allowed` nếu có; bỏ tin điểm 0."""
        mask = result.scores > 0
        if allowed is not None:
            mask &= np.isin(self.ids, np.fromiter(allowed, dtype=np.int64, count=len(allowed)))
        idx = np.flatnonzero(mask)
        if len(idx) > k:
            idx = idx[np.argpartition(-result.scores[idx], k - 1)[:k]]
        idx = idx[np.lexsort((self.ids[idx], -result.scores[idx]))]
        return [(int(self.ids[i]), float(result.scores[i])) for i in idx]


_OPEN_JOBS_SQL = """
select j.id, j.title, j.requirements, j.preferred, j.description, j.jd_text
  from core.jobs j
 where j.origin = 'crawled' and j.status = 'open'
   and (j.valid_through is null or j.valid_through >= current_date)
 order by j.id
"""


def load_open_jobs(conn) -> list[JobDoc]:
    """Tin đang mở (cùng điều kiện với api.v_open_jobs và bước gắn kỹ năng). Chỉ đọc."""
    return [JobDoc(*row) for row in conn.execute(_OPEN_JOBS_SQL).fetchall()]
