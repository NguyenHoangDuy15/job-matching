"""Kiểm tra câu giải thích trước khi hiện (S7-D01, US-30): "mọi kỹ năng nhắc tới phải có trong
bảng bằng chứng".

Năm lớp, chạy trên đầu ra JSON {fit, improve, mentions}:
  1. schema        đủ trường, kiểu đúng; mỗi mentions[].skill_id có trong bảng
  2. claim         claim khớp nhóm: has → có bằng chứng · partial → chưa rõ / khớp qua kỹ năng liên
                   quan · missing → CV chưa thể hiện
  3. dò trên chữ   Tầng 1 (SkillMatcher, từ điển 381 kỹ năng + alias) dò kỹ năng trong fit, improve
                   ĐỘC LẬP với mentions: mọi kỹ năng dò ra phải có trong bảng (tên hoặc "khớp qua");
                   fit không được nhắc kỹ năng CV chưa thể hiện; improve không nhắc kỹ năng đã có
                   bằng chứng
  4. từ lạ         từ Latin trông như tên công nghệ (Docker, C#, Node.js) nhưng không có trong bảng
                   và từ điển không nhận ra → CẢNH BÁO để đọc tay (từ điển có thể thiếu)
  5. hình thức     2–3 câu, ≤ max_chars, không từ chỉ mức thành thạo, không "không biết", chỉ số có
                   trong bảng, không email / số điện thoại

Vi phạm lớp 1–3 về kỹ năng là "bịa" (FABRICATION); mọi vi phạm đều làm câu bị loại (gọi lại hoặc
câu mẫu). Cảnh báo không loại câu.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from explain.evidence import EvidenceTable
from explain.prompt import CLAIMS

FABRICATION = {"unknown_mention", "claim_mismatch", "fabricated_skill", "missing_in_fit"}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){8,10}(?!\d)")
_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
_SENT_END = re.compile(r"(?<!\d)[.!?…](?=\s|$)")
_CLAUSE = re.compile(r"[.;!?]\s+|;")
# S8 (explain-v9): kỹ năng thiếu được nhắc trong fit theo kiểu PHỦ ĐỊNH ("… nhưng CV chưa thể hiện
# Information Security, Networking" / "Git và SQL là kỹ năng bắt buộc mà CV chưa thể hiện") không
# phải nhận vơ là điểm hợp. "chưa thể hiện rõ" là tên nhóm khác (chỉ liệt kê) nên không tính.
_NEG = re.compile(r"chưa\s+thể\s+hiện(?!\s+rõ)|chưa\s+có|còn\s+thiếu|\bthiếu\b", re.I)
_POS = re.compile(r"có\s+bằng\s+chứng|đã\s+có|\bdùng\b|\bcó\s+(?!thể)", re.I)
_SENT = re.compile(r"[.;!?]")
_SLUG = re.compile(r"(?<![\w/])[a-z0-9]+(?:_[a-z0-9]+)+(?![\w])")
_LEVEL_VI = {"required": "bắt buộc", "preferred": "ưu tiên"}


def _level_word(clause: str) -> str | None:
    low = clause.casefold()
    req, pref = "bắt buộc" in low, "ưu tiên" in low
    return "required" if req and not pref else "preferred" if pref and not req else None


_ENOUGH = re.compile(r"(?<!chưa )(?<!không )(?<!gần )\b(đủ|đáp ứng|vượt|đạt)\b")
_NOT_ENOUGH = re.compile(r"\b(chưa đủ|chưa đạt|chưa đáp ứng|thiếu)\b")


def _years_claims(text: str, table: EvidenceTable) -> list[Violation]:
    """Câu nói về số năm phải đúng chiều với bảng: CV ít năm hơn tin yêu cầu thì không được nói
    đủ / đáp ứng / vượt; CV đủ năm thì không nói chưa đủ."""
    cv, need = table.cv_years, table.required_years
    out = []
    for clause in re.split(r"[.;!?]|,\s*(?:và|nhưng|trong khi|đồng thời)\s", text):
        low = clause.casefold()
        if "năm" not in low:
            continue
        if cv is None or need is None:
            compares = _ENOUGH.search(low) or _NOT_ENOUGH.search(low)
            if compares and ("mức" in low or "yêu cầu" in low):
                out.append(_v("years_claim", "bảng thiếu số năm CV hoặc tin nhưng câu so sánh"))
            continue
        if cv < need and _ENOUGH.search(low) and not _NOT_ENOUGH.search(low):
            out.append(
                _v(
                    "years_claim",
                    f"CV {cv:g} năm < tin yêu cầu {need:g} năm nhưng câu nói đủ / đáp ứng",
                )
            )
        if cv >= need and _NOT_ENOUGH.search(low):
            out.append(_v("years_claim", f"CV {cv:g} năm ≥ {need:g} năm nhưng câu nói chưa đủ"))
    return out


_TECHY = re.compile(r"(?<![\w.#+])([A-Za-z][A-Za-z0-9]*(?:[.#+][A-Za-z0-9#+]*)*[#+]*)(?![\w#+])")


@dataclass(frozen=True)
class Violation:
    code: str
    detail: str
    fabrication: bool = False

    def __str__(self) -> str:  # dùng làm phản hồi cho lượt gọi lại
        return f"{self.code}: {self.detail}"


@dataclass(frozen=True)
class GuardResult:
    violations: tuple[Violation, ...]
    warnings: tuple[Violation, ...]
    detected: tuple[str, ...]  # kỹ năng Tầng 1 dò được trên chữ

    @property
    def ok(self) -> bool:
        return not self.violations

    @property
    def fabricated(self) -> tuple[Violation, ...]:
        return tuple(v for v in self.violations if v.fabrication)


def _v(code: str, detail: str) -> Violation:
    return Violation(code, detail, code in FABRICATION)


def sentences(text: str) -> int:
    t = text.strip()
    if not t:
        return 0
    n = len(_SENT_END.findall(t))
    return n + (0 if _SENT_END.search(t[-1:] + " ") else 1)


def _num(s: str) -> str:
    return f"{float(s.replace(',', '.')):g}"


# S8 (trước UAT): câu "fit" nói CV đã đủ trong khi bảng còn kỹ năng bắt buộc CV chưa thể hiện.
# Đọc 80 giải thích v7: ~35/72 câu có bảng còn thiếu kỹ năng bắt buộc viết "…, đúng các kỹ năng bắt
# buộc của vị trí" / "đáp ứng các kỹ năng bắt buộc" (ví dụ mẫu của prompt v7 dạy cụm này). Số năm
# ("đáp ứng mức 3 năm", "đáp ứng yêu cầu 3,1 năm") không tính.
_OVERCLAIM = re.compile(
    r"(?<!\w)(?:"
    r"đúng\s+(?:như\s+)?(?:các\s+|những\s+|toàn\s+bộ\s+|tất\s+cả\s+)?(?:kỹ\s+năng|yêu\s+cầu)"
    r"|đáp\s+ứng\s+(?:được\s+)?(?:đúng\s+|đủ\s+|đầy\s+đủ\s+|toàn\s+bộ\s+|tất\s+cả\s+|mọi\s+)?"
    r"(?:các\s+|những\s+)?(?:kỹ\s+năng|yêu\s+cầu)(?!\s*(?:\d|mức))"
    r"|(?:đầy\s+đủ|toàn\s+bộ|tất\s+cả|mọi)\s+(?:các\s+)?kỹ\s+năng"
    r"|hoàn\s+toàn\s+phù\s+hợp|phù\s+hợp\s+hoàn\s+toàn"
    r")",
    re.IGNORECASE,
)


class Guard:
    def __init__(self, matcher, tax, cfg: dict):
        self.matcher = matcher
        self.tax = tax
        self.max_chars = int(cfg.get("max_chars", 420))
        self.max_sentences = int(cfg.get("max_sentences", 3))
        self.banned = [b.casefold() for b in cfg.get("banned_phrases") or []]
        self.plain = {w.casefold() for w in cfg.get("plain_words") or []}
        self.max_per_part = int(cfg.get("max_skills_per_part", 4))

    def _name(self, slug: str) -> str:
        try:
            return self.tax.get(slug).name or slug
        except Exception:  # noqa: BLE001
            return slug

    def _find(self, text: str, table: EvidenceTable) -> list:
        """Kỹ năng Tầng 1 dò trên chữ; kỹ năng nhập nhằng có trong bảng (Rust, Go, R…) được nhận
        theo đúng tên/alias mà không cần từ ngữ cảnh. Thiếu bước này, "CV thể hiện tốt Rust." lọt
        luật missing_in_fit (S8, ca r03-2570)."""
        known = table.ids() | table.via_ids()
        find_known = getattr(self.matcher, "find_known", None)
        return find_known(text, known) if find_known else self.matcher.find(text)

    def _negated(self, text: str, table: EvidenceTable) -> set[str]:
        """Kỹ năng được nhắc trong vế phủ định: sau "chưa thể hiện / thiếu" (không có "có …" chen
        giữa), hoặc trước "… là kỹ năng … mà CV chưa thể hiện"."""
        norm = " ".join(text.split())
        out: set[str] = set()
        for m in self._find(norm, table):
            lo = max((x.end() for x in _SENT.finditer(norm, 0, m.start)), default=0)
            nxt = _SENT.search(norm, m.end)
            hi = nxt.start() if nxt else len(norm)
            before = [n for n in _NEG.finditer(norm, lo, m.start)]
            if before and not _POS.search(norm, before[-1].end(), m.start):
                out.add(m.skill_id)
                continue
            after = _NEG.search(norm, m.end, hi)
            if after:
                mid = norm[m.end : after.start()]
                if re.search(r"\blà\b", mid) and not _POS.search(mid):
                    out.add(m.skill_id)
        return out

    @staticmethod
    def _strong_ok_in_improve(sid: str, text: str, table: EvidenceTable) -> bool:
        """Kỹ năng đã có bằng chứng được nhắc ở improve khi: là điểm tựa "khớp qua" của kỹ năng
        khác ("nếu đã dùng React (tính qua JavaScript)"), hoặc lời khuyên là ghi KẾT QUẢ cụ thể
        (S7-D06: không còn kỹ năng thiếu thì đây là lời khuyên hữu ích duy nhất)."""
        if sid in table.via_ids():
            return True
        low = text.casefold()
        return any(w in low for w in ("kết quả", "con số", "số liệu", "quy mô", "thành tích"))

    def _advice_rules(self, improve: str, table: EvidenceTable, audience: str) -> list[Violation]:
        """S7-D06 (đọc 20 giải thích thật): lời khuyên trong `improve` không được
        - khuyên thêm kỹ năng CV chưa thể hiện mà không kèm "nếu" (khuyến khích khai kỹ năng mình
          không có) — chỉ bản cho người tìm việc;
        - bảo "ghi rõ" một kỹ năng chỉ được tính nhờ kỹ năng liên quan (CV không có đúng kỹ năng đó)
          mà không kèm "nếu"."""
        out: list[Violation] = []
        for clause in _CLAUSE.split(improve):
            low = clause.casefold()
            if "liệt kê" in low:  # S7-D06: "API mới chỉ được liệt kê" khi API thuộc nhóm thiếu
                for m in self._find(clause, table):
                    row = table.row(m.skill_id)
                    if row is not None and row.group == "missing":
                        out.append(_v("missing_as_listed", f"nói {row.name} đã được liệt kê "
                                                           "nhưng CV chưa thể hiện"))  # fmt: skip
            if "nếu" in low:
                continue
            for m in self._find(clause, table):
                row = table.row(m.skill_id)
                if row is None:
                    continue
                if (audience == "seeker" and row.group == "missing"
                        and any(w in low for w in ("bổ sung", "thêm"))):  # fmt: skip
                    out.append(_v("unconditional_add", f"khuyên thêm {row.name} vào CV mà không "
                                                       "kèm 'nếu bạn đã dùng thật'"))  # fmt: skip
                if row.via_id and row.group != "missing" and "ghi rõ" in low:
                    out.append(_v("via_as_owned", f"bảo ghi rõ {row.name} dù CV chỉ có "
                                                  f"{row.via} (kỹ năng liên quan)"))  # fmt: skip
        return out

    def check(self, out, table: EvidenceTable, audience: str = "seeker") -> GuardResult:
        viol: list[Violation] = []
        warn: list[Violation] = []
        # ---- 1. schema -------------------------------------------------------------------
        if not isinstance(out, dict):
            return GuardResult((_v("schema", "không phải object JSON"),), (), ())
        fit, improve = out.get("fit"), out.get("improve")
        mentions = out.get("mentions")
        if not isinstance(fit, str) or not fit.strip():
            viol.append(_v("schema", "thiếu fit"))
            fit = ""
        if not isinstance(improve, str) or not improve.strip():
            viol.append(_v("schema", "thiếu improve"))
            improve = ""
        if not isinstance(mentions, list):
            viol.append(_v("schema", "mentions không phải mảng"))
            mentions = []
        ids_all = table.ids()
        via_ok = table.via_ids("strong", "weak")
        declared: dict[str, str] = {}
        # ---- 2. claim --------------------------------------------------------------------
        for m in mentions:
            sid = m.get("skill_id") if isinstance(m, dict) else None
            claim = m.get("claim") if isinstance(m, dict) else None
            if sid not in ids_all:
                viol.append(_v("unknown_mention", f"{sid!r} không có trong bảng"))
                continue
            if claim not in CLAIMS:
                viol.append(_v("schema", f"claim {claim!r} của {sid} không hợp lệ"))
                continue
            row = table.row(sid)
            okay = {
                "strong": {"has", "partial"} if row.via_id else {"has"},
                "weak": {"partial"},
                "missing": {"missing"},
            }[row.group]
            if claim not in okay:
                viol.append(
                    _v(
                        "claim_mismatch",
                        f"{row.name}: claim {claim} nhưng bảng ghi nhóm {row.group}",
                    )
                )
            declared[sid] = claim
        # ---- 3. dò trên chữ --------------------------------------------------------------
        detected: list[str] = []
        negated = self._negated(fit, table)
        for part, text in (("fit", fit), ("improve", improve)):
            found = list(dict.fromkeys(s.skill_id for s in self._find(text, table)))
            if len(found) > self.max_per_part:
                viol.append(
                    _v("too_many_skills", f"{part} nhắc {len(found)} kỹ năng > {self.max_per_part}")
                )
            for clause in _CLAUSE.split(text):
                lvl = _level_word(clause)
                if lvl is None:
                    continue
                for s in self._find(clause, table):
                    row = table.row(s.skill_id)
                    if row is not None and row.level != lvl:
                        viol.append(
                            _v(
                                "level_mismatch",
                                f"{row.name} là kỹ năng "
                                f"{_LEVEL_VI[row.level]}, câu ghi "
                                f"{_LEVEL_VI[lvl]}",
                            )
                        )
            for sid in found:
                detected.append(sid)
                row = table.row(sid)
                if row is None and sid not in table.via_ids():
                    viol.append(
                        _v(
                            "fabricated_skill",
                            f"{part} nhắc {self._name(sid)} ({sid}) không có trong bảng",
                        )
                    )
                    continue
                if (
                    part == "fit"
                    and row is not None
                    and row.group == "missing"
                    and sid not in via_ok
                    and sid not in negated
                ):
                    viol.append(
                        _v(
                            "missing_in_fit",
                            f"fit nhắc {row.name} như điểm hợp nhưng CV chưa thể hiện",
                        )
                    )
                if (part == "improve" and row is not None and row.group == "strong"
                        and not self._strong_ok_in_improve(sid, text, table)):  # fmt: skip
                    viol.append(
                        _v(
                            "strong_in_improve",
                            f"improve khuyên bổ sung {row.name} dù CV đã có bằng chứng",
                        )
                    )
                if row is not None and sid not in declared:
                    warn.append(_v("undeclared", f"{row.name} có trong chữ nhưng thiếu ở mentions"))
        # ---- 4. từ lạ --------------------------------------------------------------------
        known = set()
        for r in table.rows:
            for n in (r.name, r.via or ""):
                known.update(t.casefold() for t in re.split(r"[\s/()&-]+", n) if t)
        for text in (fit, improve):
            for m in _TECHY.finditer(text):
                tok = m.group(1).rstrip(".")
                if len(tok) < 2 or tok.casefold() in known | self.plain:
                    continue
                head = text[: m.start()].rstrip()
                sentence_start = not head or head[-1] in ".!?:;…"
                marked = any(c in tok for c in "#+") or re.search(r"[A-Za-z]\.[A-Za-z]", tok)
                capital = tok[0].isupper() and not sentence_start
                if (marked or capital) and not self.matcher.find(tok):
                    warn.append(_v("unknown_term", tok))
        # ---- 5. hình thức ----------------------------------------------------------------
        both = f"{fit} {improve}".strip()
        n = sentences(fit) + sentences(improve)
        if n > self.max_sentences:
            viol.append(_v("too_many_sentences", f"{n} câu > {self.max_sentences}"))
        if len(both) > self.max_chars:
            viol.append(_v("too_long", f"{len(both)} ký tự > {self.max_chars}"))
        low = both.casefold()
        for b in self.banned:
            if re.search(rf"(?<!\w){re.escape(b)}(?!\w)", low):
                viol.append(_v("banned_phrase", f"dùng cụm '{b}'"))
        viol += _years_claims(both, table)
        viol += self._advice_rules(improve, table, audience)
        # S8 (r04-1362: tin Project Manager H 67, CV không khớp kỹ năng nào, fit chỉ nói số năm)
        if (table.rows and all(r.group == "missing" for r in table.rows)
                and not re.search(r"chưa\s+(?:thể\s+hiện|hợp)", fit, re.I)):  # fmt: skip
            viol.append(_v("no_match_unstated", "CV không khớp kỹ năng nào của bảng nhưng fit "
                                                "không nói CV chưa thể hiện kỹ năng"))  # fmt: skip
        if any(r.group == "missing" and r.level == "required" for r in table.rows):
            hit = _OVERCLAIM.search(fit)
            if hit:
                msg = f"fit viết '{hit.group(0)}' như thể CV đủ kỹ năng, nhưng còn kỹ năng bắt buộc"
                viol.append(_v("overclaim", msg + " CV chưa thể hiện"))
        if audience == "hr" and re.search(r"(?<!\w)bạn(?!\w)", low):
            viol.append(_v("wrong_audience", "bản cho nhà tuyển dụng không được xưng 'bạn'"))
        for slug in _SLUG.findall(both):
            viol.append(_v("slug_in_text", f"viết mã '{slug}' thay vì tên kỹ năng"))
        allowed = table.numbers()
        for s in _NUMBER.findall(both):
            if _num(s) not in allowed:
                viol.append(_v("number_not_in_table", s))
        if _EMAIL.search(both) or _PHONE.search(both):
            viol.append(_v("pii", "có email / số điện thoại"))
        return GuardResult(tuple(viol), tuple(warn), tuple(detected))
