"""S6-D01: đo /match/hr-rank trên KHO TIN THẬT và CV thật, so điểm với phía ứng viên.

    uv run python scripts/bench_hr_rank.py --jobs 5 --n 50

- Kho tin: dựng snapshot như API (`MatcherDB`, role chỉ đọc `matcher_ro`, MATCHER_DATABASE_URL).
- "JD HR": lấy tin thật trong kho, ghép cột section → JD dán → gợi ý như /jd/parse (kỹ năng, số
  năm, cấp bậc) → bản ghi như S5-T05 lưu (`core.jobs` origin='hr'). Chưa có JD HR thật trên
  Supabase (02/12) nên mô phỏng đúng đường HR tạo JD.
- CV: file trong data/ (không rời máy), đọc bằng parse_cv, vector đoạn qua Workers AI (một lượt).
- Mỗi JD: `rank_hr_candidates` cho cả lô (đo thời gian) và từng CV qua đường /match/single-jd
  (JD dán) → chênh lệch lớn nhất của H, K, M, E, X (AC: 0).
Chỉ in số đo, không in nội dung CV. Không ghi DB.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))


def load_cvs(n: int):
    from bench_cv_batch import DEFAULT_DIRS, load_files

    from cvparser.pipeline import parse_cv

    out = []
    for i, (_cv_id, data, ext) in enumerate(load_files(list(DEFAULT_DIRS), n)):
        p = parse_cv(data, filename=f"cv{ext}", as_of=date(2026, 12, 2))
        if p["status"] != "parsed":
            continue
        prof = p["profile"]
        out.append({
            "cv_id": f"00000000-0000-0000-0000-{i + 1:012d}",
            "target_title": prof.get("target_title"), "years_exp": prof.get("years_exp"),
            "sections": p["sections"],
            "skills": [{"skill_id": s["skill_id"], "name": s.get("name"),
                        "evidence_level": s["evidence_level"], "evidence": s.get("evidence")}
                       for s in prof.get("skills") or []],
            "chunks": [],
        })  # fmt: skip
    return out


def hr_row(job, sb_text, lab, tax, an):
    from ranking.single import prepare_jd

    jd = prepare_jd(sb_text, lab, tax, an)
    return {
        "id": job.id, "title": jd.title,
        **{k: jd.sections.get(k) for k in ("description", "requirements", "preferred")},
        "years_exp_min": jd.years_exp_min, "seniority": jd.seniority, "work_mode": jd.work_mode,
        "job_family_id": jd.family_id,
        "skills": [{"skill_id": s, "name": n, "level": lvl} for s, n, lvl in jd.skills],
    }  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--n", type=int, default=50)
    args = ap.parse_args()
    import os

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from embedding.embedder import from_env
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.hr_rank import rank_hr_candidates, resolve_cv_vectors
    from ranking.rank import SignalsCache, cv_input_from_profile, signals
    from ranking.semantic import CvVectorCache
    from ranking.single import JdError, prepare_hr_job, prepare_jd, score_external
    from ranking.single import text_from_columns as tfc
    from retrieval.text import Analyzer
    from skillkit.levels.pipeline import SkillLabeler

    t = time.perf_counter()
    db = MatcherDB(os.environ["MATCHER_DATABASE_URL"])
    snap = db.build_snapshot()
    print(f"kho: {snap.corpus_size} tin, nạp {time.perf_counter() - t:.1f} s", flush=True)
    lab = SkillLabeler.default()
    tax, an, cfg = lab.taxonomy, Analyzer(), load_ranker_config()
    cache = CvVectorCache(from_env())
    t = time.perf_counter()
    cands = load_cvs(args.n)
    print(f"{len(cands)} CV đọc xong {time.perf_counter() - t:.1f} s", flush=True)
    t = time.perf_counter()
    vectors, vstats = resolve_cv_vectors(cands, cache.model, cache.embedder.embed)
    print(f"vector CV {vstats} {time.perf_counter() - t:.1f} s", flush=True)

    rng = random.Random(6)
    picked = rng.sample(sorted(snap.jobs), min(len(snap.jobs), args.jobs * 3))
    done, report = 0, []
    for job_id in picked:
        if done >= args.jobs:
            break
        row_db = db.job_text(snap.jobs[job_id].public_id)
        text = tfc(row_db["title"], row_db["description"], row_db["requirements"],
                   row_db["preferred"], row_db["jd_text"])  # fmt: skip
        try:
            row = hr_row(snap.jobs[job_id], text, lab, tax, an)
            paste = tfc(row["title"], row["description"], row["requirements"], row["preferred"])
            paste_jd = prepare_jd(paste, lab, tax, an)
        except JdError:
            continue
        done += 1
        hr_jd = prepare_hr_job(row, tax, an)
        times, sc = [], SignalsCache()
        for _ in range(3):  # lượt 1 tính K/E toàn kho, lượt sau trúng cache tín hiệu như API
            t = time.perf_counter()
            ranked, _ = rank_hr_candidates(
                snap, hr_jd, cands, tax, vectors=vectors, vectors_model=cache.model,
                embed=cache.vectors_for_texts, cfg=cfg, cache=sc,
            )  # fmt: skip
            times.append(time.perf_counter() - t)
        by = {r.cv_id: r for r in ranked}
        diff = {"H": 0.0, "K": 0.0, "M": 0.0, "E": 0.0, "X": 0.0}
        for c in cands:
            cv = cv_input_from_profile(c, vectors.get(c["cv_id"]), cache.model)
            kw, sem = signals(snap, cv)
            s, _ = score_external(snap, paste_jd, cv, kw, sem, tax, cfg, cache.vectors_for_texts)
            r = by[c["cv_id"]]
            diff["H"] = max(diff["H"], abs(r.score_h - (s.combined.h if s else 0.0)))
            for k, v in (("K", r.k), ("M", r.m), ("E", r.e), ("X", r.x)):
                w = s.combined.components.get(k) if s else None
                if (v is None) != (w is None):
                    diff[k] = float("inf")
                elif v is not None:
                    diff[k] = max(diff[k], abs(v - w))
        rec = {"job_id": job_id, "title": hr_jd.title[:40], "skills": len(hr_jd.skills),
               "cv": len(ranked), "first_s": round(times[0], 2),
               "warm_s": round(statistics.median(times[1:]), 3),
               "max_diff": {k: round(v, 6) for k, v in diff.items()},
               "top3_h": [r.score_h for r in ranked[:3]]}  # fmt: skip
        report.append(rec)
        print(json.dumps(rec, ensure_ascii=False), flush=True)
    worst = max(max(r["max_diff"].values()) for r in report)
    print(json.dumps({"jobs": len(report), "max_diff_all": worst,
                      "first_s_max": max(r["first_s"] for r in report)}), flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
