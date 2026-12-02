"""S4-D06: chạy Top 10 cho CV THẬT, chủ CV chấm từng việc, đo độ đúng (không ghi DB).

    # CV đã ở data/cv_real/ (gitignore, cùng bộ S3-D06, mã cvr01..cvr10 trong _map.csv)
    uv run python scripts/eval_match_real.py run --cv cvr01 cvr05 cvr06 cvr08 cvr10
    # Gửi data/eval/match_real/cvrXX.md cho chủ CV; điền cột `danh_gia` (2/1/0) + `ly_do` trong
    # data/eval/match_real_ratings.csv
    uv run python scripts/eval_match_real.py score

Chạy đúng đường của POST /match/jobs: đọc CV (cvparser) → vector đoạn CV (Workers AI) →
ranking.rank trên snapshot kho tin thật (role matcher_ro, chỉ đọc) → bỏ tin vừa đóng → Top 10.
Khác API: dùng hồ sơ máy đọc, CHƯA qua bước người dùng xác nhận kỹ năng.

Thang chấm `danh_gia`: 2 = phù hợp, sẽ ứng tuyển · 1 = tạm được / liên quan · 0 = không phù hợp.
Riêng tư: phiếu chấm và báo cáo chỉ có mã cvrXX, tên việc, công ty, điểm, kỹ năng; không có nội
dung CV.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

SRC = ROOT / "data" / "cv_real"
MAP_CSV = ROOT / "data" / "eval" / "cv_real" / "_map.csv"
OUT = ROOT / "data" / "eval" / "match_real"
RATINGS_CSV = ROOT / "data" / "eval" / "match_real_ratings.csv"
REPORT_JSON = ROOT / "reports" / "eval_match_real.json"
COLS = ["cv", "rank", "job_id", "title", "company", "score", "K", "M", "E", "X", "work_mode",
        "provinces", "khop", "thieu", "link", "danh_gia", "ly_do"]  # fmt: skip
TOP = 10


def _fmt(v) -> str:
    return "" if v is None else f"{v:.2f}"


def cmd_run(args) -> int:
    import numpy as np

    from api.match import cv_chunk_list
    from api.settings import Settings
    from cvparser.pipeline import parse_cv
    from embedding.embedder import from_env
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.rank import CvInput, MatchFilters, job_skill_names, rank, skill_rows
    from ranking.semantic import CvVectorCache
    from retrieval.bm25 import query_from_profile
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    load_env_file(("EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN", "MATCHER_DATABASE_URL"))
    settings = Settings()
    if not settings.matcher_database_url:
        print("thiếu MATCHER_DATABASE_URL (.env)")
        return 2
    embedder = from_env()
    if embedder is None:
        print("thiếu khóa Workers AI: E sẽ trống")
    with MAP_CSV.open(encoding="utf-8-sig") as f:
        files = {r["cv"]: r["file"] for r in csv.DictReader(f)}
    wanted = args.cv or sorted(files)
    db = MatcherDB(settings.matcher_database_url)
    snap = db.build_snapshot()
    print(f"kho tin: {snap.corpus_size} tin · {snap.semantic.n_chunks} đoạn")
    cache = CvVectorCache(embedder) if embedder else None
    tax, cfg = load_taxonomy(SKILLS_YAML), load_ranker_config()
    names_all = job_skill_names(snap.jobs.values())
    today = date.fromisoformat(args.as_of) if args.as_of else date.today()
    OUT.mkdir(parents=True, exist_ok=True)
    rows, summary = [], {}
    for cid in wanted:
        path = Path(args.dir) / files[cid]
        parsed = parse_cv(path.read_bytes(), filename=path.name, as_of=today)
        if parsed["status"] == "failed":
            print(f"  {cid}: không đọc được ({parsed['error']['code']})")
            continue
        prof = parsed["profile"]
        skills = [{"skill_id": s["skill_id"], "name": s["name"],
                   "evidence_level": s["evidence_level"]} for s in prof["skills"]]  # fmt: skip
        cv = {"sections": parsed["sections"], "target_title": prof["target_title"],
              "skills": skills}  # fmt: skip
        vecs = None
        if cache is not None:
            vecs = np.asarray(cache.vectors_for_texts([c.content for c in cv_chunk_list(cv)]))
        names = {s["skill_id"]: s["name"] for s in skills}
        cv_in = CvInput({s["skill_id"]: s["evidence_level"] for s in skills}, names,
                        prof["years_exp"], query_from_profile(cv), vecs,
                        cache.model if cache else None)  # fmt: skip
        out = rank(snap, cv_in, MatchFilters(), today, tax, cfg)
        pool = out.results[: TOP + 20]
        still = db.still_open([s.job.id for s in pool])
        top = [s for s in pool if s.job.id in still][:TOP]
        lines = [
            f"# {cid}: Top {TOP} việc làm",
            "",
            f"Chức danh máy đọc được: **{prof['target_title']}** · {prof['years_exp']} năm kinh"
            f" nghiệm · {len(skills)} kỹ năng: {', '.join(s['name'] for s in skills)}",
            "",
            "Chấm cột `danh_gia` trong `match_real_ratings.csv`: **2** phù hợp, sẽ ứng tuyển · "
            "**1** tạm được / liên quan · **0** không phù hợp. Sai thì ghi `ly_do` (sai nghề, sai "
            "cấp bậc, thiếu kỹ năng chính, sai công nghệ…).",
            "",
        ]
        for i, s in enumerate(top, 1):
            c = s.combined.components
            matched, missing = skill_rows(s.match, {**names_all, **names})
            khop = ", ".join(m["skill"] + ("" if m["relation"] == "exact" else f" (~{m['via']})")
                             for m in matched)  # fmt: skip
            thieu = ", ".join(f"{m['skill']}{'*' if m['level'] == 'required' else ''}"
                              for m in missing)  # fmt: skip
            link = f"https://jobmatch-web.dtt-jobmatch.workers.dev/viec-lam/{s.job.public_id}"
            rows.append({
                "cv": cid, "rank": i, "job_id": s.job.id, "title": s.job.title,
                "company": s.job.company or "", "score": f"{s.score:.1f}", "K": _fmt(c["K"]),
                "M": _fmt(c["M"]), "E": _fmt(c["E"]), "X": _fmt(c["X"]),
                "work_mode": s.job.work_mode, "provinces": "; ".join(s.job.province_names),
                "khop": khop, "thieu": thieu, "link": link,
            })  # fmt: skip
            lines += [
                f"## {i}. {s.job.title} · {s.job.company or '?'}",
                f"- Điểm **{s.score:.1f}** · K {_fmt(c['K'])} · M {_fmt(c['M'])} · "
                f"E {_fmt(c['E'])} · X {_fmt(c['X'])} · {s.job.work_mode} · "
                f"{', '.join(s.job.province_names) or '?'}",
                f"- Khớp: {khop or '(không)'}",
                f"- Thiếu (* bắt buộc): {thieu or '(không)'}",
                f"- {s.explanation}",
                f"- {link}",
                "",
            ]
        (OUT / f"{cid}.md").write_text("\n".join(lines), encoding="utf-8")
        summary[cid] = {"title": prof["target_title"], "skills": len(skills),
                        "candidates": out.candidates}  # fmt: skip
        print(f"\n{cid} · {prof['target_title']!r} · {len(skills)} kỹ năng · "
              f"{out.candidates} ứng viên")  # fmt: skip
        for r in rows[-len(top) :]:
            print(f"  {r['rank']:>2}. {r['score']:>5} K {r['K']:>4} M {r['M']:>4} E {r['E']:>4} "
                  f"X {r['X']:>4}  {r['title'][:60]} · {r['company'][:25]}")  # fmt: skip
    if RATINGS_CSV.exists() and not args.force:
        print(f"\ngiữ nguyên {RATINGS_CSV.name} (đã có, có thể đã chấm; --force để ghi đè)")
    else:
        with RATINGS_CSV.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            w.writeheader()
            w.writerows(rows)
        print(f"\n→ gửi {OUT}/cvrXX.md cho chủ CV, chấm vào {RATINGS_CSV}")
    return 0


def _dcg(gains: list[int]) -> float:
    from ranking.metrics import dcg  # dùng chung với EN-04 (build_label_pool eval)

    return dcg(gains)


def score(rows: list[dict]) -> dict:
    """Độ đúng từ phiếu đã chấm. Dùng chung cho lệnh score và test."""
    by_cv: dict[str, list[tuple[int, int]]] = {}
    reasons: Counter = Counter()
    for r in rows:
        g = (r.get("danh_gia") or "").strip()
        if g not in ("0", "1", "2"):
            continue
        by_cv.setdefault(r["cv"], []).append((int(r["rank"]), int(g)))
        if g == "0" and (r.get("ly_do") or "").strip():
            reasons[r["ly_do"].strip().lower()] += 1
    per_cv = {}
    for cid, items in sorted(by_cv.items()):
        gains = [g for _, g in sorted(items)]
        ideal = _dcg(sorted(gains, reverse=True))
        per_cv[cid] = {
            "da_cham": len(gains),
            "p_at_5": round(sum(g >= 1 for g in gains[:5]) / min(5, len(gains)), 2),
            "p_at_10": round(sum(g >= 1 for g in gains) / len(gains), 2),
            "phu_hop_at_10": sum(g == 2 for g in gains),
            "ndcg_at_10": round(_dcg(gains) / ideal, 2) if ideal else 0.0,
            "top1_phu_hop": gains[0] == 2,
        }
    n = len(per_cv) or 1
    return {
        "so_cv": len(per_cv),
        "p_at_5": round(sum(v["p_at_5"] for v in per_cv.values()) / n, 2),
        "p_at_10": round(sum(v["p_at_10"] for v in per_cv.values()) / n, 2),
        "ndcg_at_10": round(sum(v["ndcg_at_10"] for v in per_cv.values()) / n, 2),
        "top1_phu_hop": sum(v["top1_phu_hop"] for v in per_cv.values()),
        "per_cv": per_cv,
        "ly_do_sai": dict(reasons.most_common()),
    }


def cmd_score(args) -> int:
    with RATINGS_CSV.open(encoding="utf-8-sig") as f:
        res = score(list(csv.DictReader(f)))
    if not res["per_cv"]:
        print("chưa có dòng nào chấm (cột danh_gia 0/1/2)")
        return 2
    REPORT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--cv", nargs="*", help="mã cvrXX (mặc định: tất cả)")
    r.add_argument("--dir", default=str(SRC))
    r.add_argument("--as-of", help="ngày tính (YYYY-MM-DD)")
    r.add_argument("--force", action="store_true", help="ghi đè phiếu chấm đã có")
    r.set_defaults(fn=cmd_run)
    s = sub.add_parser("score")
    s.set_defaults(fn=cmd_score)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
