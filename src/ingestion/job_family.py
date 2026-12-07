"""Nhóm nghề của tin tuyển dụng → core.jobs.job_family_id (S5-D02, US-21).

Dùng cho "% tin trong nhóm nghề yêu cầu kỹ năng" (mart.skill_weekly theo nhóm). Luật ở
config/job_families.yaml:
  1. title   từ khóa trong tiêu đề, nhóm cụ thể trước (QA, DevOps, Fullstack, Data & AI, Mobile,
             Frontend, Backend)
  2. skills  tiêu đề chung chung ("Developer", "Lập trình viên") → kỹ năng bắt buộc bỏ phiếu
  3. other   không khớp → 8 "Product / BA / Khác"
"""

import re
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml

from skillkit.sections import fold

Method = Literal["title", "skills", "other"]
DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "job_families.yaml"
OTHER = 8


class _Rules:
    def __init__(self, data: dict) -> None:
        self.ids: dict[str, int] = {k: int(v) for k, v in data["ids"].items()}
        self.title = [(fam, re.compile("|".join(p))) for fam, p in data["title"].items()]
        self.generic = re.compile("|".join(data["generic_dev"]))
        self.votes = {fam: set(slugs) for fam, slugs in data["skill_votes"].items()}


@lru_cache(maxsize=4)
def load_rules(path: str | Path = DEFAULT_CONFIG) -> _Rules:
    return _Rules(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def _key(title: str | None) -> str:
    return " ".join(fold(title or "").replace("/", " / ").split())


def from_title(title: str | None, rules: _Rules | None = None) -> str | None:
    rules = rules or load_rules()
    key = _key(title)
    for fam, pattern in rules.title:
        if pattern.search(key):
            return fam
    return None


def from_skills(required: Iterable[str], rules: _Rules | None = None) -> str | None:
    """Kỹ năng bắt buộc bỏ phiếu; hòa frontend/backend → fullstack; không phiếu nào → None."""
    rules = rules or load_rules()
    req = set(required)
    count = Counter({fam: len(req & slugs) for fam, slugs in rules.votes.items()})
    top = [f for f, n in count.items() if n and n == max(count.values())]
    if not top:
        return None
    if set(top) >= {"frontend", "backend"}:
        return "fullstack"
    order = list(rules.votes)  # thứ tự trong file khi hòa
    return min(top, key=order.index)


def infer_job_family(
    title: str | None, required_skills: Iterable[str] = (), rules: _Rules | None = None
) -> tuple[int, Method]:
    """→ (job_family_id, cách suy). Luôn trả một nhóm (8 = Khác)."""
    rules = rules or load_rules()
    fam = from_title(title, rules)
    if fam:
        return rules.ids[fam], "title"
    if rules.generic.search(_key(title)):
        fam = from_skills(required_skills, rules)
        if fam:
            return rules.ids[fam], "skills"
    return OTHER, "other"


# Chuỗi này đi qua str.format(where=…): mảng rỗng của Postgres phải viết '{{}}' (ra '{}').
# Bản cũ viết '{}' nên format() ném IndexError ở MỌI lượt crawl / post-ingest từ S5-D02 (phát
# hiện 07/12/2026): nhóm nghề không được suy lại sau khi gắn kỹ năng.
_FAMILY_SQL = """
select j.id, j.title, j.job_family_id,
       coalesce(array_agg(s.slug) filter (where js.level = 'required'), '{{}}')
  from core.jobs j
  left join core.job_skills js on js.job_id = j.id
  left join ref.skills s on s.id = js.skill_id
 where j.origin = 'crawled' and ({where})
 group by j.id
"""


def update_families(conn, ids: Iterable[int] = (), include_missing: bool = True) -> int:
    """Suy lại nhóm nghề (cần kỹ năng bắt buộc đã gắn) cho `ids` + mọi tin chưa có nhóm. Chỉ ghi
    dòng đổi. Trả số dòng đã ghi; người gọi commit."""
    ids = list(ids)
    parts = []
    if ids:
        parts.append("j.id = any(%(ids)s)")
    if include_missing:
        parts.append("j.job_family_id is null")
    if not parts:
        return 0
    rows = conn.execute(_FAMILY_SQL.format(where=" or ".join(parts)), {"ids": ids}).fetchall()
    rules = load_rules()
    changes = [
        (fam, jid)
        for jid, title, old, req in rows
        if (fam := infer_job_family(title, req, rules)[0]) != old
    ]
    if changes:
        with conn.cursor() as cur:
            cur.executemany("update core.jobs set job_family_id = %s where id = %s", changes)
    return len(changes)
