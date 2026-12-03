"""Kho tin đang mở trong RAM cho API Top N (S4-D04): BM25 (K), ma trận vector (E), thông tin tin.

Ba phần nạp trong CÙNG một giao dịch REPEATABLE READ qua role chỉ đọc `matcher_ro`, nên cùng
một tập tin; `corpus_size` là N dùng tính phân vị K, E. API giữ snapshot bằng
`ranking.refresh.RefreshingIndex` (dựng lại mỗi giờ ở luồng nền).
"""

from __future__ import annotations

import contextlib
import threading
import time
from dataclasses import dataclass, field
from datetime import date

from ranking.gap import MarketIndex, load_market
from ranking.semantic import SemanticIndex
from retrieval.bm25 import KeywordIndex, load_open_jobs

_OPEN = (
    "j.origin = 'crawled' and j.status = 'open' "
    "and (j.valid_through is null or j.valid_through >= current_date)"
)
_META_SQL = f"""
select j.id, j.public_id::text, j.title, c.name, j.work_mode::text, j.valid_through, j.apply_url,
       j.years_exp_min::float8, j.seniority::text, j.job_family_id,
       coalesce(array_agg(l.province_code order by l.province_code)
                filter (where l.province_code is not null), '{{}}') as provinces,
       coalesce(array_agg(p.name order by l.province_code)
                filter (where p.name is not null), '{{}}') as province_names
  from core.jobs j
  left join core.companies c on c.id = j.company_id
  left join core.job_locations l on l.job_id = j.id
  left join ref.provinces p on p.code = l.province_code
 where {_OPEN}
 group by j.id, c.name
"""
_SKILLS_SQL = f"""
select js.job_id, s.slug, s.name, js.level::text
  from core.job_skills js
  join core.jobs j on j.id = js.job_id
  join ref.skills s on s.id = js.skill_id
 where {_OPEN} and js.level in ('required', 'preferred')
 order by js.job_id, js.level, s.slug
"""
_JOB_TEXT_SQL = """
select j.id, j.title, c.name, j.status::text, j.valid_through, j.apply_url, j.public_id::text,
       j.description, j.requirements, j.preferred, j.jd_text
  from core.jobs j left join core.companies c on c.id = j.company_id
 where j.public_id = %(pid)s::uuid and j.origin = 'crawled'
"""
_FINGERPRINT_SQL = """
select (select count(*) from core.jobs where status = 'open'),
       (select max(updated_at) from core.jobs),
       (select max(id) from core.jobs),
       (select count(*) from core.job_skills),
       (select max(labeled_at) from core.job_skills),
       (select max(id) from core.job_chunks),
       (select max(week_start) from mart.skill_weekly)
"""
_STILL_OPEN_SQL = f"select j.id from core.jobs j where j.id = any(%(ids)s) and {_OPEN}"


@dataclass(frozen=True)
class JobMeta:
    id: int
    public_id: str | None
    title: str
    company: str | None
    work_mode: str
    valid_through: date | None
    apply_url: str | None
    years_exp_min: float | None
    provinces: tuple[int, ...] = ()
    province_names: tuple[str, ...] = ()
    skills: tuple[tuple[str, str, str], ...] = ()  # (slug, tên, required | preferred)
    seniority: str | None = None  # core.seniority: lead, manager… (X dùng mức sàn số năm)
    family_id: int | None = None  # ref.job_families (S5-D02: % thị trường trong nhóm nghề)


@dataclass(frozen=True)
class Snapshot:
    jobs: dict[int, JobMeta]
    keyword: KeywordIndex
    semantic: SemanticIndex
    built_at: float = field(default_factory=time.time)
    load_seconds: float = 0.0
    market: MarketIndex = field(default_factory=MarketIndex)  # % thị trường tuần mới nhất

    @property
    def corpus_size(self) -> int:
        return len(self.jobs)


def load_snapshot(conn) -> Snapshot:
    """Đọc kho tin qua `conn` (matcher_ro). Giao dịch REPEATABLE READ: một ảnh chụp nhất quán."""
    import psycopg

    t = time.perf_counter()
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    with conn.transaction():
        meta_rows = conn.execute(_META_SQL).fetchall()
        skill_rows = conn.execute(_SKILLS_SQL).fetchall()
        docs = load_open_jobs(conn)
        semantic = SemanticIndex.from_db(conn)
        market = load_market(conn)
    skills: dict[int, list[tuple[str, str, str]]] = {}
    for job_id, slug, name, level in skill_rows:
        skills.setdefault(job_id, []).append((slug, name, level))
    jobs = {
        r[0]: JobMeta(
            id=r[0],
            public_id=r[1],
            title=r[2],
            company=r[3],
            work_mode=r[4],
            valid_through=r[5],
            apply_url=r[6],
            years_exp_min=r[7],
            seniority=r[8],
            family_id=r[9],
            provinces=tuple(r[10]),
            province_names=tuple(r[11]),
            skills=tuple(skills.get(r[0], ())),
        )
        for r in meta_rows
    }
    keyword = KeywordIndex.build([d for d in docs if d.id in jobs])
    return Snapshot(jobs, keyword, semantic, load_seconds=time.perf_counter() - t, market=market)


class MatcherDB:
    """Kết nối chỉ đọc dùng lại giữa các request (kiểm tin còn mở) và để dựng snapshot."""

    def __init__(self, dsn: str, connect_timeout: int = 10):
        self.dsn = dsn
        self.connect_timeout = connect_timeout
        self._conn = None
        self._lock = threading.Lock()

    def connect(self):
        import psycopg

        return psycopg.connect(
            self.dsn,
            connect_timeout=self.connect_timeout,
            prepare_threshold=None,  # an toàn khi đi qua pooler Supavisor
            options="-c default_transaction_read_only=on",
        )

    def build_snapshot(self) -> Snapshot:
        with self.connect() as conn:
            return load_snapshot(conn)

    def warm(self) -> None:
        """Mở sẵn kết nối lúc khởi động: lượt Top N đầu không phải chờ mở kết nối (~0,5 s)."""
        with contextlib.suppress(Exception):  # lỗi mạng lúc khởi động: lượt đầu thử lại
            self.still_open([0])

    def job_skill_evidence(self, job_id: int) -> dict[str, str | None]:
        """Câu JD chứa từng kỹ năng của MỘT tin (đoạn trích song song, S5-D02)."""
        sql = (
            "select s.slug, js.evidence from core.job_skills js join ref.skills s on "
            "s.id = js.skill_id where js.job_id = %(id)s"
        )
        with self.connect() as conn:
            return dict(conn.execute(sql, {"id": job_id}).fetchall())

    def job_text(self, public_id: str) -> dict | None:
        """Tin crawl theo public_id, kể cả đã đóng / hết hạn (S5-D01: link cũ vẫn chấm được)."""
        cols = ("id", "title", "company", "status", "valid_through", "apply_url", "public_id",
                "description", "requirements", "preferred", "jd_text")  # fmt: skip
        with self.connect() as conn:
            row = conn.execute(_JOB_TEXT_SQL, {"pid": public_id}).fetchone()
        return dict(zip(cols, row, strict=True)) if row else None

    def fingerprint(self) -> tuple:
        """Dấu vân tay rẻ của mọi thứ snapshot đọc (S7-D04): tin mở, lần sửa tin mới nhất, thẻ
        kỹ năng (số dòng + lần gắn mới nhất `labeled_at`: gắn lại mà số dòng không đổi vẫn bắt
        được), đoạn vector mới nhất, tuần thống kê thị trường. Chỉ đếm / max trên cột hẹp.
        Không đổi → RefreshingIndex không dựng lại kho (~40 giây CPU trên Render 0,1 CPU)."""
        with self.connect() as conn:
            return tuple(conn.execute(_FINGERPRINT_SQL).fetchone())

    def still_open(self, ids: list[int]) -> set[int]:
        """Trong `ids`, các tin vẫn còn mở và còn hạn NGAY LÚC NÀY (snapshot có thể cũ ≤ 1 giờ)."""
        if not ids:
            return set()
        with self._lock:
            for attempt in (1, 2):
                try:
                    if self._conn is None or self._conn.closed:
                        self._conn = self.connect()
                        self._conn.autocommit = True
                    rows = self._conn.execute(_STILL_OPEN_SQL, {"ids": ids}).fetchall()
                    return {r[0] for r in rows}
                except Exception:
                    self._conn = None  # kết nối hỏng (pooler đóng): mở lại một lần
                    if attempt == 2:
                        raise
        return set()
