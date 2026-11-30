"""S5-D01: đo trên kho thật — cùng tin ở Top N và chấm lẻ có ra cùng điểm không (không ghi DB).

    uv run python scripts/bench_single_jd.py   # cần MATCHER_DATABASE_URL + khóa Workers AI (.env)

Mỗi CV thật (data/cv_real, mã cvrXX của S3-D06) → Top 10 bằng ranking.rank, rồi với từng tin:
  A. chọn tin   (score_in_corpus): phải lệch 0
  B. dán lại văn bản của chính tin đó (prepare_jd + score_external): đo độ lệch H, K, M, E, X
In thời gian từng bước của đường B (đường chậm nhất của API).
"""

import csv
import statistics
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

CVS = ["cvr01", "cvr05", "cvr06", "cvr08", "cvr10"]


def main() -> int:
    from api.match import build_cv_input, cv_chunk_list
    from api.settings import Settings
    from cvparser.pipeline import parse_cv
    from embedding.embedder import from_env
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.rank import MatchFilters, rank, signals
    from ranking.semantic import CvVectorCache
    from ranking.single import prepare_jd, score_external, score_in_corpus, text_from_columns
    from retrieval.bm25 import load_open_jobs
    from retrieval.text import Analyzer
    from skillkit.levels.pipeline import SKILLS_YAML, SkillLabeler
    from skillkit.taxonomy import load_taxonomy

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_env_file(("EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN", "MATCHER_DATABASE_URL"))
    settings = Settings()
    db = MatcherDB(settings.matcher_database_url)
    snap = db.build_snapshot()
    with db.connect() as conn:
        docs = {d.id: d for d in load_open_jobs(conn)}
    cache = CvVectorCache(from_env())
    tax, cfg = load_taxonomy(SKILLS_YAML), load_ranker_config()
    labeler, analyzer = SkillLabeler.default(), Analyzer()
    with (ROOT / "data/eval/cv_real/_map.csv").open(encoding="utf-8-sig") as f:
        files = {r["cv"]: r["file"] for r in csv.DictReader(f)}
    print(f"kho {snap.corpus_size} tin · {cfg.version}")
    diff_a, rows, t_prep, t_score = [], [], [], []
    for cid in CVS:
        path = ROOT / "data/cv_real" / files[cid]
        parsed = parse_cv(path.read_bytes(), filename=path.name, as_of=date.today())
        prof = parsed["profile"]
        skills = [{"skill_id": s["skill_id"], "name": s["name"],
                   "evidence_level": s["evidence_level"]} for s in prof["skills"]]  # fmt: skip
        cv = {"sections": parsed["sections"], "target_title": prof["target_title"],
              "skills": skills, "years_exp": prof["years_exp"]}  # fmt: skip
        vecs = cache.vectors_for_texts([c.content for c in cv_chunk_list(cv)])
        cv_in = build_cv_input(cv, np.asarray(vecs), cache)
        top = rank(snap, cv_in, MatchFilters(), date.today(), tax, cfg).results[:10]
        kw, sem = signals(snap, cv_in)
        for s in top:
            a = score_in_corpus(snap, s.job.id, cv_in, kw, sem, tax, cfg)
            diff_a.append(abs(a.score - s.score))
            d = docs[s.job.id]
            text = text_from_columns(
                d.title, d.description, d.requirements, d.preferred, d.jd_text
            )  # như người dùng dán từ trang tin (có tiêu đề mục)
            t = time.perf_counter()
            jd = prepare_jd(text, labeler, tax, analyzer)
            t_prep.append((time.perf_counter() - t) * 1000)
            t = time.perf_counter()
            b, _ = score_external(snap, jd, cv_in, kw, sem, tax, cfg, cache.vectors_for_texts)
            t_score.append((time.perf_counter() - t) * 1000)
            ca, cb = s.combined.components, b.combined.components
            rows.append({"cv": cid, "job": s.job.id, "title": s.job.title[:45], "H_top": s.score,
                         "H_paste": b.score, "dH": b.score - s.score,
                         **{f"d{k}": None if ca[k] is None or cb[k] is None else cb[k] - ca[k]
                            for k in "KMEX"},
                         "x_none": (ca["X"] is None) != (cb["X"] is None)})  # fmt: skip
    print(f"A. chọn tin: {len(diff_a)} tin · lệch H lớn nhất {max(diff_a):.6f}")
    dh = [abs(r["dH"]) for r in rows]
    print(f"B. dán lại văn bản: lệch |H| trung vị {statistics.median(dh):.2f} · p90 "
          f"{np.percentile(dh, 90):.2f} · lớn nhất {max(dh):.2f} · ≤ 3 điểm: "
          f"{sum(x <= 3 for x in dh)}/{len(dh)}")  # fmt: skip
    for k in "KMEX":
        vals = [abs(r[f"d{k}"]) for r in rows if r[f"d{k}"] is not None]
        print(f"   |Δ{k}| trung vị {statistics.median(vals):.3f} · lớn nhất {max(vals):.3f}"
              f" ({len(vals)} cặp có cả hai)")  # fmt: skip
    print(f"   X có/không khác nhau: {sum(r['x_none'] for r in rows)} cặp")
    print(f"   thời gian: chuẩn bị JD p50 {statistics.median(t_prep):.0f} ms · chấm (gồm vector "
          f"JD) p50 {statistics.median(t_score):.0f} ms · max {max(t_score):.0f} ms")  # fmt: skip
    print("\n5 cặp lệch nhiều nhất:")
    for r in sorted(rows, key=lambda r: -abs(r["dH"]))[:5]:
        comp = " ".join(f"Δ{k} {r[f'd{k}']:+.2f}" for k in "KMEX" if r[f"d{k}"] is not None)
        print(f"  {r['cv']} {r['job']:>5} {r['title']:<45} {r['H_top']:.1f} → {r['H_paste']:.1f}"
              f" ({r['dH']:+.1f}) {comp}{' · X bị bỏ / thêm' if r['x_none'] else ''}")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
