"""S8-D02 (US-33): tái hiện lỗi matching/AI ghi được trong buổi UAT.

    # 1. Tìm lượt chấm của người tham gia (email chỉ dùng để tra, không in ra, không ghi file)
    uv run python scripts/uat_repro.py find --email nguoi.thu@example.com --since "2026-12-22 09:00"
    # 2. Các lượt người dùng bấm "Giải thích này sai" / "Không liên quan"
    uv run python scripts/uat_repro.py feedback --since "2026-12-22 09:00"
    # 3. Gói tái hiện một lượt chấm (Top N, Chấm 1 JD, HR xếp hạng); --rerun chấm lại bằng code
    #    + kho tin hiện tại, đúng đường API của loại lượt đó
    uv run python scripts/uat_repro.py show 123 --rerun

Đọc production bằng DATABASE_URL trong phiên `read only`; chấm lại dùng MATCHER_DATABASE_URL (role
chỉ đọc), vector CV lấy từ app.cv_chunks đã lưu (không gọi Workers AI nếu đoạn CV không đổi).

Đầu ra ở data/uat/ (gitignored):
  req_<id>.json   gói đầy đủ để sửa lỗi (hồ sơ CV đã che PII, kết quả, giải thích, góp ý)
  req_<id>.md     đoạn dán vào issue: KHÔNG có email, mã người dùng, văn bản CV hay góp ý tự do
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

OUT = ROOT / "data" / "uat"
TZ = ZoneInfo("Asia/Ho_Chi_Minh")
KIND_VI = {"seeker_topn": "Việc phù hợp (Top N)", "seeker_single": "Chấm 1 JD",
           "hr_rank": "HR xếp hạng ứng viên"}  # fmt: skip
EVIDENCE_VI = {"strong": "có bằng chứng", "listed": "chỉ liệt kê", "user_added": "tự thêm"}

_FIND_SQL = """
select r.id, r.kind::text, r.created_at, r.top_n, r.latency_ms, r.engine_version,
       (select count(*) from app.match_results m where m.request_id = r.id),
       (select string_agg(j.title, ' | ' order by m.rank)
          from app.match_results m join core.jobs j on j.id = m.job_id
         where m.request_id = r.id and m.rank <= 3)
  from app.match_requests r
 where r.requester_id = %(uid)s
   and r.created_at >= %(since)s and r.created_at < %(until)s
 order by r.created_at
"""
_REQUEST_SQL = """
select r.id, r.kind::text, r.requester_id, r.cv_id, r.job_id, r.top_n, r.filters, r.weights,
       r.engine_version, r.corpus_size, r.latency_ms, r.created_at
  from app.match_requests r where r.id = %s
"""
_CV_SQL = """
select c.target_title, c.years_exp::float8, c.parse_status, c.profile_confirmed_at,
       coalesce(c.parsed_sections, '{}'::jsonb), c.owner_user_id is null,
       coalesce((select jsonb_agg(jsonb_build_object('skill_id', r.slug, 'name', r.name,
                                                     'evidence_level', s.evidence_level,
                                                     'evidence', s.evidence)
                                  order by r.slug)
                   from app.cv_skills s join ref.skills r on r.id = s.skill_id
                  where s.cv_id = c.id
                    and (c.profile_confirmed_at is null or s.confirmed)), '[]'::jsonb)
  from app.cvs c where c.id = %s
"""
_RESULTS_SQL = """
select m.rank, m.job_id, j.title, co.name, j.status::text, m.score_h::float8, m.k, m.m, m.e, m.x,
       m.gap, m.explanation, m.cv_id, c.years_exp::float8,
       (select count(*) from app.cv_skills s where s.cv_id = m.cv_id)
  from app.match_results m
  left join core.jobs j on j.id = m.job_id
  left join core.companies co on co.id = j.company_id
  left join app.cvs c on c.id = m.cv_id
 where m.request_id = %s order by m.rank
"""
# Tin của lượt Chấm 1 JD / HR xếp hạng: cột section + kỹ năng đã lưu (như eval_en06 _CLOSED_SQL)
_JOB_SQL = """
select j.id, j.origin::text, j.status::text, j.title, j.description, j.requirements, j.preferred,
       j.jd_text, j.years_exp_min::float8, j.seniority::text, j.work_mode::text, j.job_family_id,
       coalesce(jsonb_agg(jsonb_build_object('skill_id', s.slug, 'name', s.name,
                                             'level', js.level::text))
                filter (where s.slug is not null), '[]'::jsonb)
  from core.jobs j
  left join core.job_skills js on js.job_id = j.id and js.level in ('required', 'preferred')
  left join ref.skills s on s.id = js.skill_id
 where j.id = %s
 group by j.id
"""
_JOB_KEYS = (
    "id",
    "origin",
    "status",
    "title",
    "description",
    "requirements",
    "preferred",
    "jd_text",
    "years_exp_min",
    "seniority",
    "work_mode",
    "job_family_id",
    "skills",
)
_FEEDBACK_SQL = """
select f.id, f.request_id, f.rank, f.kind, f.created_at, f.comment, f.explanation, f.meta
  from app.feedback f where {where} order by f.created_at
"""
_CHUNKS_SQL = """
select section, chunk_no, content, embedding::text
  from app.cv_chunks where cv_id = %s and model = %s order by section, chunk_no
"""


# ---- tiện ích -----------------------------------------------------------------------------
def connect():
    import psycopg

    from ingestion.crawl import load_env_file

    load_env_file(("DATABASE_URL",))
    conn = psycopg.connect(os.environ["DATABASE_URL"].replace("+psycopg", ""))
    conn.execute("set transaction read only")
    return conn


def parse_time(s: str | None, default: datetime) -> datetime:
    """'2026-12-22 09:00' hoặc '2026-12-22' theo giờ Việt Nam."""
    if not s:
        return default
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ)


def anon(user_id) -> str:
    """Nhãn ổn định cho người dùng trong báo cáo (không đảo ngược về mã gốc)."""
    return "u-" + hashlib.sha256(str(user_id).encode()).hexdigest()[:6] if user_id else "—"


def local(dt: datetime) -> str:
    return dt.astimezone(TZ).strftime("%d/%m %H:%M:%S")


def num(v, digits: int = 3) -> str:
    return "—" if v is None else f"{float(v):.{digits}f}".replace(".", ",")


# ---- find ---------------------------------------------------------------------------------
def cmd_find(args) -> int:
    now = datetime.now(TZ)
    since = parse_time(args.since, now.replace(hour=0, minute=0, second=0, microsecond=0))
    until = parse_time(args.until, now)
    with connect() as conn:
        if args.email:
            row = conn.execute(
                "select id from auth.users where lower(email) = lower(%s)", (args.email,)
            ).fetchone()
            if row is None:
                print("không thấy tài khoản với email này")
                return 2
            uid = row[0]
        else:
            uid = args.user_id
        rows = conn.execute(_FIND_SQL, {"uid": uid, "since": since, "until": until}).fetchall()
    print(f"{anon(uid)} · {local(since)} → {local(until)} · {len(rows)} lượt")
    for rid, kind, at, top_n, ms, eng, n, top3 in rows:
        print(f"  #{rid:<6} {local(at)}  {KIND_VI.get(kind, kind):<22} N={top_n or '—':<3} "
              f"{n} kết quả · {ms or '—'} ms · {eng}\n          top 3: {top3 or '—'}")  # fmt: skip
    if rows:
        print(f"→ uv run python scripts/uat_repro.py show {rows[-1][0]} --rerun")
    return 0


# ---- feedback -----------------------------------------------------------------------------
def cmd_feedback(args) -> int:
    since = parse_time(args.since, datetime(2026, 1, 1, tzinfo=TZ))
    with connect() as conn:
        rows = conn.execute(_FEEDBACK_SQL.format(where="f.created_at >= %s"), (since,)).fetchall()
    print(f"{len(rows)} góp ý từ {local(since)}")
    for _fid, rid, rank, kind, at, comment, _expl, meta in rows:
        src = (meta or {}).get("source", "")
        print(f"  {local(at)}  {kind:<18} lượt #{rid} hạng {rank} {src} "
              f"{'· có ghi chú' if comment else ''}")  # fmt: skip
    return 0


# ---- show ---------------------------------------------------------------------------------
def load_request(conn, rid: int) -> dict | None:
    r = conn.execute(_REQUEST_SQL, (rid,)).fetchone()
    if r is None:
        return None
    keys = ("id", "kind", "requester_id", "cv_id", "job_id", "top_n", "filters", "weights",
            "engine_version", "corpus_size", "latency_ms", "created_at")  # fmt: skip
    req = dict(zip(keys, r, strict=True))
    cv = None
    if req["cv_id"]:
        c = conn.execute(_CV_SQL, (req["cv_id"],)).fetchone()
        if c:
            cv = {"target_title": c[0], "years_exp": c[1], "parse_status": c[2],
                  "profile_confirmed": c[3] is not None, "sections": c[4], "hr_cv": c[5],
                  "skills": c[6]}  # fmt: skip
    res_keys = ("rank", "job_id", "title", "company", "job_status", "score", "K", "M", "E", "X",
                "gap", "explanation", "cv_id", "cv_years", "cv_skills")  # fmt: skip
    results = [dict(zip(res_keys, x, strict=True)) for x in conn.execute(_RESULTS_SQL, (rid,))]
    job = None
    if req["job_id"] and req["kind"] != "seeker_topn":
        row = conn.execute(_JOB_SQL, (req["job_id"],)).fetchone()
        job = dict(zip(_JOB_KEYS, row, strict=True)) if row else None
    fb = conn.execute(_FEEDBACK_SQL.format(where="f.request_id = %s"), (rid,)).fetchall()
    feedback = [{"id": f[0], "rank": f[2], "kind": f[3], "created_at": f[4].isoformat(),
                 "comment": f[5], "explanation": f[6], "meta": f[7]} for f in fb]  # fmt: skip
    return {"request": req, "cv": cv, "job": job, "results": results, "feedback": feedback}


def cv_vectors_from_db(conn, cv_id, cv: dict, cache):
    """Như api.match.cv_vectors: dùng vector đã lưu nếu khớp đúng các đoạn hiện tại."""
    import numpy as np

    from embedding.chunker import cv_record_chunks

    chunks = cv_record_chunks(cv.get("sections"), cv.get("target_title"), cv.get("skills"))
    if not chunks:
        return None, "CV không có đoạn nào"
    want = [(c.section, c.chunk_no, c.content) for c in chunks]
    model = getattr(cache, "model", None) or os.environ.get("EMBED_MODEL", "")
    stored = conn.execute(_CHUNKS_SQL, (cv_id, model)).fetchall() if model else []
    by_key = {(s, n, t): e for s, n, t, e in stored}
    if stored and len(stored) == len(want) and all(k in by_key for k in want):
        return np.asarray([json.loads(by_key[k]) for k in want], dtype=np.float32), "đã lưu"
    if cache is None:
        return None, "thiếu khóa Workers AI: E không xác định"
    return cache.vectors_for_texts([c.content for c in chunks]), "vector hóa lại"


def _engine():
    """Kho tin hiện tại (role chỉ đọc), cấu hình, cây kỹ năng, cache vector CV (Workers AI)."""
    from embedding.embedder import from_env
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.semantic import CvVectorCache
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    load_env_file(("MATCHER_DATABASE_URL", "EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN"))
    emb = from_env()
    cache = CvVectorCache(emb) if emb is not None else None
    snap = MatcherDB(os.environ["MATCHER_DATABASE_URL"].replace("+psycopg", "")).build_snapshot()
    return snap, load_ranker_config(), load_taxonomy(SKILLS_YAML), cache


def rerun(conn, bundle: dict) -> dict:
    """Chấm lại bằng engine + kho tin hiện tại, đúng đường API của loại lượt chấm."""
    kind = bundle["request"]["kind"]
    fn = {"seeker_topn": rerun_topn, "seeker_single": rerun_single, "hr_rank": rerun_hr}.get(kind)
    if fn is None:
        return {"skipped": f"chưa hỗ trợ chấm lại loại {kind}"}
    if kind != "hr_rank" and bundle["cv"] is None:
        return {"skipped": "CV của lượt này đã bị xóa"}
    if kind != "seeker_topn" and bundle.get("job") is None:
        return {"skipped": "tin / JD của lượt này đã bị xóa"}
    snap, cfg, tax, cache = _engine()
    out = fn(conn, bundle, snap, cfg, tax, cache)
    return {"engine_version": cfg.version, "corpus_size": snap.corpus_size, **out}


def rerun_topn(conn, bundle, snap, cfg, tax, cache) -> dict:
    """Top N: cùng bộ lọc và N như lượt gốc; tin cũ giờ ở hạng nào, tin nào mới vào."""
    from ranking.rank import MatchFilters, cv_input_from_profile, rank

    req, cv = bundle["request"], bundle["cv"]
    vectors, vec_note = cv_vectors_from_db(conn, req["cv_id"], cv, cache)
    f = req["filters"] or {}
    filters = MatchFilters(tuple(f.get("provinces") or ()), tuple(f.get("work_modes") or ()))
    cv_in = cv_input_from_profile(cv, vectors, getattr(cache, "model", None))
    out = rank(snap, cv_in, filters, date.today(), tax, cfg, keep=200)
    pos = {s.job.id: (i, s) for i, s in enumerate(out.results, start=1)}
    top_n = req["top_n"] or 10
    orig = {r["job_id"]: r for r in bundle["results"]}
    rows = []
    for r in bundle["results"]:
        i, s = pos.get(r["job_id"], (None, None))
        why = None
        if s is None:
            gone = r["job_id"] not in snap.jobs
            why = "tin đã đóng / không còn trong kho" if gone else "ngoài 200 tin đầu hoặc bị lọc"
        rows.append(_row(r["rank"], f"#{r['job_id']}", r["score"], i, s, why))
    new_in = [
        {"rank_now": i, "label": f"#{s.job.id} {s.job.title}", "score_now": s.score}
        for i, s in enumerate(out.results[:top_n], start=1)
        if s.job.id not in orig
    ]
    return {"vectors": vec_note, "notes": list(out.notes), "rows": rows, "new_in_top": new_in}


def rerun_single(conn, bundle, snap, cfg, tax, cache) -> dict:
    """Chấm 1 JD như api.match_single: tin còn trong kho → score_in_corpus; tin đã đóng hoặc JD
    người dùng dán → gắn kỹ năng LẠI từ văn bản bằng code hiện tại (prepare_jd), score_external."""
    from ranking.rank import cv_input_from_profile, signals
    from ranking.single import prepare_jd, score_external, score_in_corpus, text_from_columns
    from retrieval.text import Analyzer
    from skillkit.levels.pipeline import SkillLabeler

    req, cv, job = bundle["request"], bundle["cv"], bundle["job"]
    vectors, vec_note = cv_vectors_from_db(conn, req["cv_id"], cv, cache)
    cv_in = cv_input_from_profile(cv, vectors, getattr(cache, "model", None))
    kw, sem = signals(snap, cv_in)
    if job["id"] in snap.jobs:
        scored, how = score_in_corpus(snap, job["id"], cv_in, kw, sem, tax, cfg), "tin trong kho"
        skills = [slug for slug, _, _ in snap.jobs[job["id"]].skills]
    else:
        text = text_from_columns(job["title"], job["description"], job["requirements"],
                                 job["preferred"], job["jd_text"])  # fmt: skip
        jd = prepare_jd(text, SkillLabeler.default(), tax, Analyzer())
        embed = cache.vectors_for_texts if (cache is not None and vectors is not None) else None
        scored, _ = score_external(snap, jd, cv_in, kw, sem, tax, cfg, embed)
        how = "gắn kỹ năng lại từ văn bản JD"
        skills = [slug for slug, _, _ in jd.skills]
    before = bundle["results"][0] if bundle["results"] else {"rank": 1, "score": None}
    stored = sorted(s["skill_id"] for s in job["skills"])
    return {
        "vectors": vec_note,
        "notes": [f"JD chấm lại theo: {how}"],
        "rows": [_row(before["rank"], f"#{job['id']}", before["score"], 1 if scored else None,
                      scored, None if scored else "không chấm được (thiếu mọi thành phần)")],
        "new_in_top": [],
        "jd_skills": {"luc_luu": stored, "bay_gio": sorted(skills),
                      "them": sorted(set(skills) - set(stored)),
                      "mat": sorted(set(stored) - set(skills))},
    }  # fmt: skip


def rerun_hr(conn, bundle, snap, cfg, tax, cache) -> dict:
    """HR xếp hạng: chấm lại đúng các CV của lượt gốc với JD HR đã lưu (rank_hr_candidates)."""
    from ranking.hr_rank import rank_hr_candidates
    from ranking.single import prepare_hr_job
    from retrieval.text import Analyzer

    job = bundle["job"]
    jd = prepare_hr_job(job, tax, Analyzer())
    cands, vectors, notes = [], {}, []
    for r in bundle["results"]:
        if not r["cv_id"]:
            continue
        row = conn.execute(_CV_SQL, (r["cv_id"],)).fetchone()
        if row is None:
            notes.append(f"CV hạng {r['rank']} đã bị xóa")
            continue
        cand = {"cv_id": str(r["cv_id"]), "target_title": row[0], "years_exp": row[1],
                "sections": row[4], "skills": row[6]}  # fmt: skip
        vectors[cand["cv_id"]], _ = cv_vectors_from_db(conn, r["cv_id"], cand, cache)
        cands.append(cand)
    embed = cache.vectors_for_texts if cache is not None else None
    ranked, _ = rank_hr_candidates(snap, jd, cands, tax, vectors=vectors, embed=embed, cfg=cfg,
                                   vectors_model=getattr(cache, "model", None))  # fmt: skip
    now = {c.cv_id: c for c in ranked}
    rows = []
    for r in bundle["results"]:
        c = now.get(str(r["cv_id"]))
        comps = None if c is None else {"K": c.k, "M": c.m, "E": c.e, "X": c.x}
        rows.append({"rank_before": r["rank"], "label": anon_cv(r["cv_id"]),
                     "score_before": r["score"], "rank_now": None if c is None else c.rank,
                     "score_now": None if c is None else c.score_h, "components_now": comps,
                     "why_missing": None if c else "CV đã bị xóa"})  # fmt: skip
    vec = sum(v is not None for v in vectors.values())
    return {"vectors": f"{vec}/{len(cands)} CV có vector", "notes": notes, "rows": rows,
            "new_in_top": []}  # fmt: skip


def _row(rank_before, label, score_before, rank_now, scored, why) -> dict:
    return {
        "rank_before": rank_before,
        "label": label,
        "score_before": score_before,
        "rank_now": rank_now,
        "score_now": None if scored is None else scored.score,
        "components_now": None if scored is None else scored.combined.components,
        "why_missing": why,
    }


def anon_cv(cv_id) -> str:
    """Nhãn ứng viên trong báo cáo: không dùng candidate_label (HR có thể đặt bằng tên thật)."""
    return "c-" + hashlib.sha256(str(cv_id).encode()).hexdigest()[:6] if cv_id else "—"


def to_markdown(b: dict) -> str:
    req, cv, res = b["request"], b["cv"], b["results"]
    f = req["filters"] or {}
    filt = ", ".join(f"{k}={v}" for k, v in f.items() if v) or "không lọc"
    lines = [
        f"### Lượt chấm #{req['id']} · {KIND_VI.get(req['kind'], req['kind'])}",
        "",
        f"- Lúc: {local(req['created_at'])} · người dùng {anon(req['requester_id'])} · "
        f"N={req['top_n'] or '—'} · bộ lọc: {filt}",
        f"- Engine: `{req['engine_version']}` · trọng số {json.dumps(req['weights'])} · "
        f"kho {req['corpus_size'] or '—'} tin · {req['latency_ms'] or '—'} ms",
    ]
    if cv:
        by_level: dict[str, list[str]] = {}
        for s in cv["skills"]:
            by_level.setdefault(s["evidence_level"], []).append(s["name"])
        skills = "; ".join(
            f"{EVIDENCE_VI.get(k, k)}: {', '.join(v)}" for k, v in sorted(by_level.items())
        )
        lines += [
            f"- CV: chức danh “{cv['target_title'] or '—'}” · {num(cv['years_exp'], 1)} năm KN · "
            f"hồ sơ {'đã' if cv['profile_confirmed'] else 'chưa'} xác nhận · "
            f"{len(cv['skills'])} kỹ năng",
            f"- Kỹ năng CV: {skills or '—'}",
        ]
    job = b.get("job")
    if job:
        lv = [s["level"] for s in job["skills"]]
        lines.append(
            f"- JD #{job['id']} “{job['title']}” · nguồn {job['origin']} · {job['status']} · "
            f"{lv.count('required')} kỹ năng bắt buộc, {lv.count('preferred')} ưu tiên · "
            f"{num(job['years_exp_min'], 1)} năm"
        )
    hr = req["kind"] == "hr_rank"
    lines += ["", f"| Hạng | {'Ứng viên' if hr else 'Tin'} | H | K | M | E | X | Khớp / thiếu | "
                  "Giải thích |", "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for r in res:
        gap = r["gap"] or {}
        if hr:
            title = (f"{anon_cv(r['cv_id'])} ({r['cv_skills']} kỹ năng, "
                     f"{num(r['cv_years'], 1)} năm)")  # fmt: skip
        else:
            title = f"#{r['job_id']} {r['title'] or '—'} ({r['company'] or '—'})"
        if not hr and r["job_status"] and r["job_status"] != "open":
            title += f" [{r['job_status']}]"
        lines.append(
            f"| {r['rank']} | {title} | {num(r['score'], 1)} | {num(r['K'])} | {num(r['M'])} | "
            f"{num(r['E'])} | {num(r['X'])} | {len(gap.get('matched') or [])} / "
            f"{len(gap.get('missing') or [])} | {'có' if r['explanation'] else '—'} |"
        )
    if b["feedback"]:
        lines += ["", "**Góp ý của người dùng trên lượt này**", ""]
        for fb in b["feedback"]:
            note = " · có ghi chú (xem gói local)" if fb["comment"] else ""
            lines.append(f"- hạng {fb['rank']}: `{fb['kind']}`{note}")
    rr = b.get("rerun")
    if rr and "skipped" in rr:
        lines += ["", f"_Chấm lại: {rr['skipped']}_"]
    elif rr:
        lines += ["", f"**Chấm lại {date.today():%d/%m} bằng `{rr['engine_version']}`** "
                      f"(kho {rr['corpus_size']} tin, vector CV: {rr['vectors']})", "",
                  "| Hạng lúc UAT | Mục | H lúc UAT | Hạng bây giờ | H bây giờ | Ghi chú |",
                  "|---|---|---|---|---|---|"]  # fmt: skip
        for x in rr["rows"]:
            lines.append(
                f"| {x['rank_before']} | {x['label']} | {num(x.get('score_before'), 1)} | "
                f"{x['rank_now'] or '—'} | {num(x['score_now'], 1)} | {x['why_missing'] or ''} |"
            )
        if rr["new_in_top"]:
            lines.append("")
            lines.append(
                "Mới vào Top N: "
                + "; ".join(f"{x['rank_now']}. {x['label']}" for x in rr["new_in_top"])
            )
        js = rr.get("jd_skills")
        if js and (js["them"] or js["mat"]):
            lines.append(
                f"- Kỹ năng JD đổi so với lúc chấm: thêm {', '.join(js['them']) or '—'}; "
                f"mất {', '.join(js['mat']) or '—'}"
            )
        for n in rr["notes"]:
            lines.append(f"- {n}")
    lines += ["", f"_Gói đầy đủ: `data/uat/req_{req['id']}.json` (máy người sửa lỗi)_", ""]
    return "\n".join(lines)


def _json_default(o):
    if isinstance(o, datetime | date):
        return o.isoformat()
    return str(o)


def cmd_show(args) -> int:
    with connect() as conn:
        b = load_request(conn, args.request_id)
        if b is None:
            print(f"không thấy lượt chấm #{args.request_id}")
            return 2
        if args.rerun:
            b["rerun"] = rerun(conn, b)
    OUT.mkdir(parents=True, exist_ok=True)
    js, md = OUT / f"req_{args.request_id}.json", OUT / f"req_{args.request_id}.md"
    js.write_text(json.dumps(b, ensure_ascii=False, indent=1, default=_json_default), "utf-8")
    text = to_markdown(b)
    md.write_text(text, encoding="utf-8")
    print(text)
    print(f"→ {js.relative_to(ROOT)}\n→ {md.relative_to(ROOT)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    who = f.add_mutually_exclusive_group(required=True)
    who.add_argument("--email")
    who.add_argument("--user-id")
    f.add_argument("--since", help="'2026-12-22 09:00' giờ VN; mặc định 0 giờ hôm nay")
    f.add_argument("--until")
    f.set_defaults(fn=cmd_find)
    fb = sub.add_parser("feedback")
    fb.add_argument("--since")
    fb.set_defaults(fn=cmd_feedback)
    s = sub.add_parser("show")
    s.add_argument("request_id", type=int)
    s.add_argument("--rerun", action="store_true", help="chấm lại bằng code + kho tin hiện tại")
    s.set_defaults(fn=cmd_show)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
