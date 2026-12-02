"""Đo AC S6-D02 "Đổi N phản hồi ≤ 300 ms": RPC api.hr_ranked_top (Top N + lọc, không chấm lại).

    # 1. Dựng DB thử: luồng RLS local (Docker jm-pg, database rlsci, migration 0001→0042)
    # 2. Đo:
    uv run python scripts/bench_hr_topn.py --dsn postgresql://postgres:postgres@localhost:55432/rlsci

Chỉ chạy trên Postgres local (từ chối host khác: script ghi dữ liệu thử). Dựng 200 JD HR của
công ty A trong dữ liệu RLS, mỗi JD 50 CV parsed (8 kỹ năng), 5 lượt hr_rank × 50 kết quả (50.000
dòng match_results), rồi gọi hr_ranked_top dưới JWT của HR (role authenticated, RLS bật) với
N ∈ {5, 10, 20, tất cả} × 4 bộ lọc. In p50/p95/max thời gian phía DB; cộng thời gian một vòng
mạng tới Supabase (`--rtt-dsn`, đo `select 1`, chỉ đọc) để ước tổng thời gian FE thấy.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from urllib.parse import urlparse

ORG = "10000000-0000-0000-0000-00000000000a"
HR = "00000000-0000-0000-0000-00000000000b"
CLAIMS = json.dumps({"sub": HR, "user_role": "hr", "account_status": "active", "org_id": ORG})
LIMIT_MS = 300.0


def seed(conn, n_jobs: int, rng: random.Random) -> list[int]:
    skills = [r[0] for r in conn.execute("select slug from ref.skills order by slug limit 120")]
    jobs = []
    with conn.transaction():
        for j in range(n_jobs):
            job_id = conn.execute(
                "insert into core.jobs (origin, org_id, title, title_norm) "
                "values ('hr', %s, %s, %s) returning id",
                (ORG, f"Bench JD {j}", f"bench jd {j}"),
            ).fetchone()[0]
            jobs.append(job_id)
            cvs = []
            for c in range(50):
                cv_id = conn.execute(
                    "insert into app.cvs (org_id, job_id, uploaded_by, candidate_label, "
                    "storage_path, file_sha256, mime, size_bytes, parse_status, years_exp, "
                    "target_title) values (%s, %s, %s, %s, %s, %s, 'application/pdf', 1000, "
                    "'parsed', %s, 'Dev') returning id",
                    (ORG, job_id, HR, f"cv{c}.pdf", f"o/{ORG}/{job_id}/bench-{c}.pdf",
                     rng.randbytes(32), round(rng.uniform(0, 10), 1)),
                ).fetchone()[0]  # fmt: skip
                mine = rng.sample(skills, 8)
                conn.execute(
                    "insert into app.cv_skills (cv_id, skill_id, evidence_level) "
                    "select %s, s.id, 'listed' from ref.skills s where s.slug = any(%s)",
                    (cv_id, mine),
                )
                cvs.append((cv_id, mine))
            for _ in range(5):  # 5 lượt chấm, lượt cuối là "gần nhất"
                req = conn.execute(
                    "insert into app.match_requests (kind, requester_id, job_id, top_n, weights, "
                    "engine_version, corpus_size, latency_ms) values ('hr_rank', %s, %s, 50, "
                    "'{}'::jsonb, 'bench', 1564, 500) returning id",
                    (HR, job_id),
                ).fetchone()[0]
                order = sorted(cvs, key=lambda _: rng.random())
                for rank, (cv_id, mine) in enumerate(order, 1):
                    gap = {"strong": [{"skill_id": s} for s in mine[:3]],
                           "weak": [{"skill_id": s} for s in mine[3:5]], "missing": []}  # fmt: skip
                    conn.execute(
                        "insert into app.match_results (request_id, rank, job_id, cv_id, "
                        "score_h, k, m, e, x, gap, explanation) values (%s, %s, %s, %s, %s, "
                        "0.5, 0.5, 0.5, 1, %s, 'bench')",
                        (req, rank, job_id, cv_id, round(100 - rank * 1.5, 2), json.dumps(gap)),
                    )
    conn.execute("analyze app.match_requests; analyze app.match_results; analyze app.cvs")
    return jobs


def timed(conn, sql: str, args: tuple) -> float:
    t = time.perf_counter()
    conn.execute(sql, args).fetchall()
    return (time.perf_counter() - t) * 1000


def stats(ms: list[float]) -> dict:
    s = sorted(ms)
    return {"n": len(s), "p50": round(statistics.median(s), 1),
            "p95": round(s[min(len(s) - 1, round(0.95 * (len(s) - 1)))], 1),
            "max": round(s[-1], 1)}  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--jobs", type=int, default=200)
    ap.add_argument("--rtt-dsn", default=None, help="DSN chỉ đọc tới Supabase để đo một vòng mạng")
    args = ap.parse_args()
    host = urlparse(args.dsn).hostname
    if host not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit("Chỉ chạy trên Postgres local: script ghi dữ liệu thử.")
    import psycopg

    rng = random.Random(546)
    with psycopg.connect(args.dsn, autocommit=True) as conn:
        t = time.perf_counter()
        jobs = seed(conn, args.jobs, rng)
        print(f"dựng {len(jobs)} JD × 50 CV × 5 lượt chấm: {time.perf_counter() - t:.1f} s",
              flush=True)  # fmt: skip
        conn.execute("set role authenticated")
        conn.execute("select set_config('request.jwt.claims', %s, false)", (CLAIMS,))
        sample = rng.sample(jobs, 20)
        cases = {
            "không lọc": (None, None, None),
            "năm KN ≥ 3": (3, None, None),
            "kỹ năng bắt buộc": (None, "{%s}", None),
            "trạng thái Mới": (None, None, "new"),
        }
        out: dict[str, dict] = {}
        rpc = "select api.hr_ranked_top(%s, %s, %s, %s::text[], %s)"
        for _ in range(2):  # làm nóng cache
            timed(conn, rpc, (sample[0], 10, None, None, None))
        for name, (years, skills, status) in cases.items():
            for n in (5, 10, 20, 0):
                ms = []
                for job_id in sample:
                    sk = None
                    if skills:
                        slug = conn.execute(
                            "select s.slug from app.cv_skills cs join ref.skills s on s.id = "
                            "cs.skill_id join app.cvs c on c.id = cs.cv_id where c.job_id = %s "
                            "limit 1", (job_id,)).fetchone()[0]  # fmt: skip
                        sk = skills % slug
                    for _ in range(3):
                        ms.append(timed(conn, rpc, (job_id, n, years, sk, status)))
                out[f"{name} · N={n or 'tất cả'}"] = stats(ms)
        view = "select * from api.v_hr_ranked_candidates where job_id = %s order by rank"
        out["view FE hiện dùng (cả 50 dòng)"] = stats([timed(conn, view, (j,)) for j in sample * 3])
        conn.execute("reset role")
    for k, v in out.items():
        print(json.dumps({"case": k, **v}, ensure_ascii=False), flush=True)
    worst = max(v["p95"] for v in out.values())
    rtt = None
    if args.rtt_dsn:
        with psycopg.connect(args.rtt_dsn) as rc:
            rc.execute("select 1")
            rtt = stats([timed(rc, "select 1", ()) for _ in range(20)])
        print(json.dumps({"rtt_supabase_ms": rtt}), flush=True)
    est = worst + (rtt["p95"] if rtt else 0)
    print(json.dumps({"db_p95_worst_ms": worst, "estimate_total_p95_ms": round(est, 1),
                      "ac_300ms": est <= LIMIT_MS}), flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
