"""Sinh giải thích có kiểm duyệt (S7-D01, US-30).

    bảng bằng chứng ─► cache? ─► Gemini (schema, enum kỹ năng = bảng) ─► Guard
                                     ▲ trượt: gọi lại 1 lần kèm lỗi        │ đạt → trả + ghi cache
                                     └──────────────────────────────────────┘
    hết giờ (4 giây) / lỗi / không có khóa / vẫn trượt ─► câu mẫu dựng từ bảng (cũng qua Guard)

Không bao giờ trả câu chưa qua Guard. Chỉ câu đạt mới vào cache.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from explain.evidence import EvidenceTable, trim
from explain.guard import Guard, GuardResult
from explain.prompt import build_prompt, response_schema
from skillkit.llm.gateway import LlmConfig, LlmError, load_llm_config

CONFIG = Path(__file__).resolve().parents[2] / "config" / "explain.yaml"
PURPOSE = "explain"


@lru_cache(maxsize=2)
def load_explain_config(path: str | Path = CONFIG) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


@dataclass
class Explanation:
    fit: str
    improve: str
    source: str  # llm | cache | template
    model: str | None = None
    mentions: list = field(default_factory=list)
    attempts: list = field(default_factory=list)  # mỗi lượt gọi: status, vi phạm
    warnings: list = field(default_factory=list)
    tokens: dict = field(default_factory=lambda: {"input": 0, "output": 0})
    ms: int = 0
    audience: str = "seeker"
    reason: str | None = None  # câu mẫu vì: no_key · busy · no_skills · rejected · llm_error
    table_hash: str = ""  # sha256 bảng đã cắt + prompt_version + audience (khóa cache)

    @property
    def text(self) -> str:
        return f"{self.fit.strip()} {self.improve.strip()}".strip()


def polish(out: dict, table: EvidenceTable) -> dict:
    """Sửa hình thức không đổi nghĩa, TRƯỚC Guard: mã slug trong bảng → tên (ci_cd → CI/CD), tên
    sai hoa thường → đúng tên trong bảng (typescript → TypeScript), số thập phân kiểu Việt
    (4.5 → 4,5; 6.0 → 6)."""
    if not isinstance(out, dict):
        return out
    names = {}
    for r in table.rows:
        names[r.id] = r.name
        if r.via_id and r.via:
            names[r.via_id] = r.via

    def fix(text):
        if not isinstance(text, str):
            return text
        for slug, name in names.items():
            if "_" in slug:
                text = re.sub(rf"(?<![\w/]){re.escape(slug)}(?![\w])", name, text)
        for name in sorted({n for n in names.values() if len(n) >= 2}, key=len, reverse=True):
            text = re.sub(
                rf"(?<![\w.#+]){re.escape(name)}(?![\w#+])",
                lambda _m, n=name: n,
                text,
                flags=re.IGNORECASE,
            )
        text = re.sub(r"(?<![\w.,])(\d+)[.,]0(?![\d\w])", r"\1", text)
        return re.sub(r"(?<![\w.])(\d+)\.(\d+)(?![\w.])", r"\1,\2", text)

    return {**out, "fit": fix(out.get("fit")), "improve": fix(out.get("improve"))}


def _years(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " và " + names[-1]


def template(table: EvidenceTable, audience: str = "seeker") -> dict:
    """Câu mẫu chỉ ghép tên kỹ năng trong bảng: dùng khi không có / không tin được LLM.
    audience hr: gọi "ứng viên", việc nên làm là hỏi thêm khi phỏng vấn."""
    hr = audience == "hr"
    rows = table.rows
    strong, n = [], 0
    for r in (r for r in rows if r.group == "strong"):
        cost = 2 if r.via else 1  # "X (qua Y)" nhắc 2 kỹ năng
        if n + cost > 3:
            break
        strong.append(r)
        n += cost
    weak = [r for r in rows if r.group == "weak"]
    missing = [r for r in rows if r.group == "missing"]
    fit = []
    if strong:
        names = [f"{r.name} (qua {r.via})" if r.via else r.name for r in strong]
        fit.append(f"CV có bằng chứng cho {_join(names)}, là kỹ năng tin này cần.")
    elif weak:
        names = [f"{r.name} (tính qua {r.via})" if r.via else r.name for r in weak[:2]]
        fit.append(f"CV có liên quan tới {_join(names)} nhưng chưa thể hiện rõ trong kinh nghiệm "
                   "hoặc dự án.")  # fmt: skip
    elif rows:
        fit.append("CV chưa thể hiện các kỹ năng chính tin này yêu cầu.")
    else:
        fit.append("Tin này không ghi rõ kỹ năng yêu cầu nên điểm dựa vào nội dung CV và tin.")
    if table.cv_years is not None and table.required_years is not None:
        enough = "đủ" if table.cv_years >= table.required_years else "chưa đủ"
        fit.append(
            f"{'Ứng viên' if hr else 'Bạn'} có {_years(table.cv_years)} năm kinh nghiệm, "
            f"{enough} mức "
            f"{_years(table.required_years)} năm tin yêu cầu."
        )
    miss = sorted(missing, key=lambda r: r.level != "required")[:2]
    if missing and hr:
        improve = (
            f"Nên hỏi thêm về {_join([r.name for r in miss])} khi phỏng vấn, vì CV chưa thể hiện."
        )
    elif weak and hr:
        names = _join([r.name for r in weak[:2]])
        improve = f"Nên hỏi ứng viên đã dùng {names} thế nào, vì CV mới chỉ liệt kê."
    elif hr:
        improve = "Có thể hỏi thêm kết quả cụ thể của từng dự án khi phỏng vấn."
    elif missing:
        improve = (
            f"Nên bổ sung {_join([r.name for r in miss])} nếu đã dùng thật, vì CV chưa thể hiện."
        )
    elif weak:
        improve = (
            f"Nếu đã dùng {_join([r.name for r in weak[:2]])}, nên ghi rõ việc đó vào mục Kinh "
            "nghiệm hoặc Dự án."
        )
    else:
        improve = "Có thể ghi thêm kết quả cụ thể của từng dự án để CV rõ ràng hơn."
    named = strong + ([] if strong else weak[:3]) + (miss if missing else weak[:2])
    claim = {"strong": "has", "weak": "partial", "missing": "missing"}
    mentions = {
        r.id: {
            "skill_id": r.id,
            "claim": "partial" if (r.via and r.group == "strong") else claim[r.group],
        }
        for r in named
    }
    return {"fit": " ".join(fit), "improve": improve, "mentions": list(mentions.values())}


class Explainer:
    def __init__(
        self,
        client,
        store,
        guard: Guard,
        cfg: dict | None = None,
        llm_cfg: LlmConfig | None = None,
        clock=time.perf_counter,
    ):
        self.client = client  # GeminiClient | None (không có khóa → luôn câu mẫu)
        self.store = store
        self.guard = guard
        self.cfg = cfg or load_explain_config()
        self.llm_cfg = llm_cfg or load_llm_config()
        self.clock = clock

    def _done(self, out: dict, res: GuardResult, source: str, t0: float, **kw) -> Explanation:
        return Explanation(
            fit=out["fit"].strip(),
            improve=out["improve"].strip(),
            source=source,
            mentions=list(out.get("mentions") or []),
            warnings=[str(w) for w in res.warnings],
            ms=round((self.clock() - t0) * 1000),
            **kw,
        )

    def prepare(self, table: EvidenceTable) -> EvidenceTable:
        """Bảng thật sự gửi LLM và dùng để kiểm (mỗi nhóm ≤ max_per_group kỹ năng)."""
        n = self.cfg.get("max_per_group")
        return trim(table, n) if n else table

    def key(self, table: EvidenceTable, audience: str = "seeker") -> bytes:
        """Khóa cache của bảng ĐÃ CẮT: phiên bản prompt + người đọc + nội dung bảng."""
        return self.prepare(table).digest(f"{self.cfg['prompt_version']}|{audience}")

    def explain(
        self, table: EvidenceTable, audience: str = "seeker", allow_llm=True
    ) -> Explanation:
        """`table`: bảng đầy đủ (build_table); kiểm tra theo bảng đã cắt (prepare).
        allow_llm=False (hết lượt gọi): chỉ đọc cache, trượt thì câu mẫu (reason busy)."""
        t0 = self.clock()
        cfg = self.cfg
        key = self.key(table, audience)
        table = self.prepare(table)
        models = list(cfg.get("models") or [])
        attempts: list[dict] = []
        tokens = {"input": 0, "output": 0}
        meta = {"audience": audience, "table_hash": key.hex()}
        reason = "no_key" if self.client is None else ("no_skills" if not table.rows else None)
        if self.client is not None and table.rows:
            for model in models:
                hit = self.store.get(key, model) if self.store else None
                if hit is None:
                    continue
                res = self.guard.check(hit, table, audience)
                if res.ok:  # cache chỉ chứa câu đạt; kiểm lại phòng khi đổi Guard
                    self.store.usage(model, 0, 0, 0.0, True, round((self.clock() - t0) * 1000))
                    return self._done(hit, res, "cache", t0, model=model, **meta)
            if not (allow_llm() if callable(allow_llm) else allow_llm):
                models, reason = [], "busy"
            budget = float(cfg.get("budget_s", 4.0))
            feedback = None
            for i in range(1 + int(cfg.get("retries", 1)) if models else 0):
                left = budget - (self.clock() - t0)
                if left <= 0 or (i > 0 and left < float(cfg.get("min_retry_s", 1.5))):
                    attempts.append({"status": "no_time"})
                    break
                model = models[0]
                prompt = build_prompt(
                    table,
                    int(cfg["max_chars"]),
                    feedback,
                    int(cfg.get("max_skills_per_part", 4)),
                    audience,
                )
                gen = self.llm_cfg.generation.get(model) or {}
                t_call = self.clock()
                try:
                    out, u = self.client.generate_json(
                        model, prompt, response_schema(table), gen, left
                    )
                except LlmError as e:
                    attempts.append({"status": "error", "error": e.code})
                    reason = "llm_error"
                    if e.code.startswith("http_5"):  # quá tải tạm thời: thử lại nếu còn giờ
                        continue
                    break
                tokens = {k: tokens[k] + u[k] for k in tokens}
                if self.store:
                    self.store.usage(
                        model,
                        u["input"],
                        u["output"],
                        self.llm_cfg.cost(model, u["input"], u["output"]),
                        False,
                        round((self.clock() - t_call) * 1000),
                    )
                out = polish(out, table)
                res = self.guard.check(out, table, audience)
                attempts.append(
                    {
                        "status": "ok" if res.ok else "rejected",
                        "raw": out,
                        "violations": [str(v) for v in res.violations],
                        "fabricated": [str(v) for v in res.fabricated],
                    }
                )
                if res.ok:
                    if self.store:
                        self.store.put(key, model, out)
                    return self._done(
                        out, res, "llm", t0, model=model, attempts=attempts, tokens=tokens, **meta
                    )
                feedback = [str(v) for v in res.violations]
                reason = "rejected"
        out = template(table, audience)
        res = self.guard.check(out, table, audience)
        if not res.ok:  # câu mẫu luôn phải đạt (có test); phòng hờ: chỉ câu an toàn nhất
            out = {
                "fit": "Điểm phù hợp dựa trên kỹ năng, kinh nghiệm và nội dung CV so với tin.",
                "improve": "Xem bảng kỹ năng bên dưới để biết nên bổ sung gì.",
                "mentions": [],
            }
            res = self.guard.check(out, table, audience)
        return self._done(
            out, res, "template", t0, attempts=attempts, tokens=tokens, reason=reason, **meta
        )


def from_env(tax, *, api_key: str | None = None, store=None) -> Explainer:
    """Explainer với Gemini nếu có khóa (api_key / LLM_API_KEY), không thì chỉ câu mẫu."""
    import os

    from skillkit.llm.gateway import GeminiClient, MemoryStore
    from skillkit.matcher import SkillMatcher

    llm_cfg = load_llm_config()
    key = (api_key or os.environ.get("LLM_API_KEY", "")).strip()
    client = GeminiClient(key, llm_cfg.endpoint) if key else None
    cfg = load_explain_config()
    return Explainer(
        client,
        store if store is not None else MemoryStore(),
        Guard(SkillMatcher(tax), tax, cfg),
        cfg,
        llm_cfg,
    )
