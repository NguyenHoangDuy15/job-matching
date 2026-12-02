"""EN-06 / S6-D04: BM25-only, vector-only, hybrid trên tập nhãn EN-04 → nDCG@10, P@10.

    # 1. Thành phần K, M, E, X của 620 cặp bằng engine đang chạy, trên kho tin hiện tại
    #    (chỉ đọc qua MATCHER_DATABASE_URL; CV đọc tại máy, vector đoạn qua Workers AI)
    uv run python scripts/eval_en06.py components
    # 2. Chốt chia dev/test theo CV (một lần; ghi config/en06_split.yaml, đưa lên git)
    uv run python scripts/eval_en06.py split
    # 3. Bảng 3 hệ trên 30 CV / nửa dev / nửa test + nhóm nghề + phép kiểm nhãn người
    uv run python scripts/eval_en06.py eval

Giao thức và thống kê: src/eval/ranking_eval.py. Kết quả: reports/en06_eval.md (số tổng hợp,
không có nội dung CV); dữ liệu từng cặp ở data/eval/label_pool/ (không lên git).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from scripts.build_label_pool import (  # noqa: E402
    HUMAN_DIR,
    OUT,
    POOL_JSON,
    _cv_files,
    _latest,
    drop_fast,
)

COMPONENTS_JSON = OUT / "components.json"
EVAL_JSON = OUT / "en06_eval.json"
SPLIT_YAML = ROOT / "config" / "en06_split.yaml"
REPORT_MD = ROOT / "reports" / "en06_eval.md"
NAMES = {"bm25": "BM25-only (K)", "vector": "Vector-only (E)", "hybrid": "Hybrid (H)"}
FAMILY_VI = {"backend": "Backend", "frontend": "Frontend", "fullstack": "Fullstack",
             "mobile": "Mobile", "data_ai": "Data & AI", "devops": "DevOps", "qa": "QA",
             "other": "Product / BA / Khác"}  # fmt: skip

_CLOSED_SQL = """
select j.id, j.title, j.description, j.requirements, j.preferred, j.jd_text,
       j.years_exp_min::float8, j.seniority::text, j.work_mode::text, j.job_family_id,
       coalesce(jsonb_agg(jsonb_build_object('skill_id', s.slug, 'name', s.name,
                                             'level', js.level::text))
                filter (where s.slug is not null), '[]'::jsonb)
  from core.jobs j
  left join core.job_skills js on js.job_id = j.id and js.level in ('required', 'preferred')
  left join ref.skills s on s.id = js.skill_id
 where j.id = any(%s)
 group by j.id
"""


# ---- components ---------------------------------------------------------------------------
def cmd_components(args) -> int:
    import os

    import psycopg

    from cvparser.pipeline import parse_cv
    from embedding.chunker import cv_record_chunks
    from embedding.embedder import from_env
    from eval.ranking_eval import hybrid_score
    from ingestion.crawl import load_env_file
    from ingestion.job_family import infer_job_family, load_rules
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.rank import cv_input_from_profile, score_job, signals
    from ranking.semantic import CvVectorCache
    from ranking.single import prepare_hr_job, score_external
    from retrieval.text import Analyzer
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    load_env_file(("EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN", "MATCHER_DATABASE_URL"))
    pool = json.loads(POOL_JSON.read_text(encoding="utf-8"))
    as_of = date.fromisoformat(pool["built"])  # cùng ngày tính số năm KN như lúc gán nhãn
    embedder = from_env()
    if embedder is None:
        print("thiếu khóa Workers AI: không tính được E")
        return 2
    dsn = os.environ["MATCHER_DATABASE_URL"].replace("+psycopg", "")
    db = MatcherDB(dsn)  # phiên chỉ đọc
    snap = db.build_snapshot()
    tax, cfg, an = load_taxonomy(SKILLS_YAML), load_ranker_config(), Analyzer()
    cache = CvVectorCache(embedder)
    fam_rules = load_rules()
    fam_name = {v: k for k, v in fam_rules.ids.items()}

    pairs_by_cv: dict[str, list[dict]] = defaultdict(list)
    for p in pool["pairs"]:
        pairs_by_cv[p["cv"]].append(p)
    pool_jobs = {int(j) for j in pool["jobs"]}
    closed_ids = sorted(pool_jobs - set(snap.jobs))
    closed: dict[int, object] = {}
    if closed_ids:
        with psycopg.connect(dsn) as conn:
            conn.execute("set transaction read only")
            for row in conn.execute(_CLOSED_SQL, (closed_ids,)).fetchall():
                (jid, title, desc, req, pref, jd_text, years, sen, wm, fam, skills) = row
                if not any((desc, req, pref)):
                    desc = jd_text  # tin chỉ có văn bản gộp: đưa vào Mô tả như lúc crawl
                closed[jid] = prepare_hr_job(
                    {"title": title, "description": desc, "requirements": req,
                     "preferred": pref, "years_exp_min": years, "seniority": sen,
                     "work_mode": wm, "job_family_id": fam, "skills": skills}, tax, an)  # fmt: skip
    print(f"kho: {snap.corpus_size} tin · tin trong pool: {len(pool_jobs)} "
          f"(còn mở {len(pool_jobs) - len(closed_ids)}, đã đóng {len(closed_ids)})")  # fmt: skip

    rows, cvs, mismatch = [], {}, 0
    for code, path in _cv_files():
        if code not in pairs_by_cv:
            continue
        parsed = parse_cv(path.read_bytes(), filename=path.name, as_of=as_of)
        if parsed["status"] != "parsed":
            print(f"  {code}: không đọc được ({parsed['error']['code']})")
            continue
        prof = parsed["profile"]
        profile = {"target_title": prof["target_title"], "years_exp": prof["years_exp"],
                   "sections": parsed["sections"],
                   "skills": [{"skill_id": s["skill_id"], "name": s["name"],
                               "evidence_level": s["evidence_level"]}
                              for s in prof["skills"]]}  # fmt: skip
        chunks = cv_record_chunks(profile["sections"], profile["target_title"], profile["skills"])
        vecs = cache.vectors_for_texts([c.content for c in chunks])
        cv_in = cv_input_from_profile(profile, vecs, cache.model)
        kw, sem = signals(snap, cv_in)
        strong = [s["skill_id"] for s in profile["skills"] if s["evidence_level"] == "strong"]
        fam_id, _ = infer_job_family(prof["target_title"], strong, fam_rules)
        cvs[code] = {"family": fam_name.get(fam_id, "other"), "source": code[0]}
        for p in pairs_by_cv[code]:
            jid = int(p["job_id"])
            if jid in snap.jobs:
                k = kw.k_of(jid) if kw is not None else None
                e = sem.e_of(jid) if sem is not None else None
                scored = score_job(snap.jobs[jid], cv_in, k, e, tax, cfg)
                bm25 = float(kw.scores[kw._pos[jid]]) if kw is not None else None
                e_raw = float(sem.raw[sem._pos[jid]]) if (sem is not None and
                                                          jid in sem._pos) else None  # fmt: skip
                in_corpus = True
            else:
                scored, raw = score_external(snap, closed[jid], cv_in, kw, sem, tax, cfg,
                                             cache.vectors_for_texts)  # fmt: skip
                bm25, e_raw, in_corpus = raw.get("bm25"), raw.get("e_raw"), False
            comps = scored.combined.components if scored is not None else {}
            h = scored.combined.h if scored is not None else None
            rec = {"pair_id": p["pair_id"], "cv": code, "job_id": jid,
                   **{c: comps.get(c) for c in ("K", "M", "E", "X")},
                   "bm25": bm25, "e_raw": e_raw, "H": h, "in_corpus": in_corpus}  # fmt: skip
            if h is not None and hybrid_score(rec, cfg) != h:
                mismatch += 1
            rows.append(rec)
        print(f"  {code}: {len(pairs_by_cv[code])} cặp · nhóm {cvs[code]['family']}")
    if mismatch:
        print(f"CẢNH BÁO: {mismatch} cặp H tính lại khác H của engine")
        return 1
    COMPONENTS_JSON.write_text(json.dumps({
        "meta": {"built": date.today().isoformat(), "pool_built": pool["built"],
                 "corpus_size": snap.corpus_size, "ranker": cfg.version,
                 "weights": cfg.weights, "embed_model": cache.model,
                 "closed_jobs": len(closed_ids)},
        "cvs": cvs, "rows": rows,
    }, ensure_ascii=False, indent=1), encoding="utf-8")  # fmt: skip
    print(f"→ {COMPONENTS_JSON} ({len(rows)} cặp, {len(cvs)} CV); H tính lại khớp engine")
    return 0


# ---- split --------------------------------------------------------------------------------
def cmd_split(args) -> int:
    import yaml

    from eval.ranking_eval import split_cvs

    if SPLIT_YAML.exists() and not args.force:
        print(f"{SPLIT_YAML} đã chốt; --force nếu thật sự muốn chia lại (KHÔNG làm sau khi đã "
              "xem kết quả test)")  # fmt: skip
        return 1
    comp = json.loads(COMPONENTS_JSON.read_text(encoding="utf-8"))
    split = split_cvs(comp["cvs"], seed=args.seed)
    fam = {cv: comp["cvs"][cv]["family"] for cv in comp["cvs"]}
    head = ("# EN-06 (S6-D04): chia 30 CV của tập nhãn EN-04 thành dev / test, CHỐT TRƯỚC khi đo.\n"
            "# Theo CV (không theo cặp), phân tầng theo nhóm nghề rồi nguồn (r thật, f mẫu, s giả "
            "lập).\n# S6-D05 grid search trọng số CHỈ trên dev; test chỉ dùng để báo kết quả.\n"
            f"# Sinh bởi scripts/eval_en06.py split (seed {args.seed}); không sửa tay.\n"
            )  # fmt: skip
    body = {"seed": args.seed, "dev": split["dev"], "test": split["test"],
            "family": dict(sorted(fam.items()))}  # fmt: skip
    SPLIT_YAML.write_text(head + yaml.safe_dump(body, allow_unicode=True, sort_keys=False),
                          encoding="utf-8")  # fmt: skip
    for half in ("dev", "test"):
        ids = split[half]
        src = dict(sorted(Counter(c[0] for c in ids).items()))
        fams = dict(sorted(Counter(fam[c] for c in ids).items()))
        print(f"{half}: {len(ids)} CV · nguồn {src} · {fams}")
    return 0


# ---- eval ---------------------------------------------------------------------------------
def load_inputs():
    import yaml

    comp = json.loads(COMPONENTS_JSON.read_text(encoding="utf-8"))
    gold = json.loads((OUT / "gold.json").read_text(encoding="utf-8"))
    split = yaml.safe_load(SPLIT_YAML.read_text(encoding="utf-8"))
    by_cv: dict[str, list[dict]] = defaultdict(list)
    for r in comp["rows"]:
        by_cv[r["cv"]].append(r)
    return comp, gold, split, by_cv


def human_labels() -> dict[str, float]:
    """Trung bình nhãn người (Tùng, Thịnh chấm chồng; Duy kiểm) theo cặp, bỏ nhãn < 5 giây."""
    rows = []
    for f in sorted(HUMAN_DIR.glob("*.jsonl")):
        rows += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line]
    rows, _ = drop_fast([r for r in rows if r.get("source") != "claude-proxy"])
    per: dict[str, list[int]] = defaultdict(list)
    for labels in _latest(rows).values():
        for pid, lab in labels.items():
            per[pid].append(lab)
    return {pid: sum(v) / len(v) for pid, v in per.items()}


def cmd_eval(args) -> int:
    from eval.ranking_eval import (
        SYSTEMS,
        bootstrap_ci,
        evaluate_system,
        mean,
        paired_test,
        pairwise_agreement,
        system_key,
    )
    from ranking.components import load_ranker_config

    comp, gold, split, by_cv = load_inputs()
    cfg = load_ranker_config()
    halves = {"all": sorted(by_cv), "dev": split["dev"], "test": split["test"]}
    per = {s: evaluate_system(by_cv, gold, system_key(s, cfg), halves["all"]) for s in SYSTEMS}
    res: dict = {"meta": {**comp["meta"], "ranker_eval": cfg.version}, "tables": {}}
    for half, cvs in halves.items():
        tab = {}
        for s in SYSTEMS:
            nd = [per[s][c]["ndcg"] for c in cvs if c in per[s]]
            pp = [per[s][c]["p"] for c in cvs if c in per[s]]
            tab[s] = {"ndcg": mean(nd), "ndcg_ci": bootstrap_ci(nd), "p": mean(pp),
                      "p_ci": bootstrap_ci(pp), "cvs": len(nd)}  # fmt: skip
        tests = {}
        for other in ("bm25", "vector"):
            d_nd = [
                per["hybrid"][c]["ndcg"] - per[other][c]["ndcg"]
                for c in cvs
                if per["hybrid"][c]["ndcg"] is not None and per[other][c]["ndcg"] is not None
            ]
            d_p = [per["hybrid"][c]["p"] - per[other][c]["p"] for c in cvs]
            tests[f"hybrid_vs_{other}"] = {"d_ndcg": mean(d_nd), "p_ndcg": paired_test(d_nd),
                                          "d_p": mean(d_p), "p_p": paired_test(d_p)}  # fmt: skip
        res["tables"][half] = {"systems": tab, "tests": tests}
    fam = defaultdict(list)
    for cv in halves["all"]:
        fam[comp["cvs"][cv]["family"]].append(cv)
    res["family"] = {f: {"cvs": len(cvs), **{s: {"ndcg": mean(per[s][c]["ndcg"] for c in cvs),
                                                  "p": mean(per[s][c]["p"] for c in cvs)}
                                              for s in SYSTEMS}}
                     for f, cvs in sorted(fam.items(), key=lambda kv: -len(kv[1]))}  # fmt: skip
    diag = {}
    for comp_name in ("M", "X"):
        pc = evaluate_system(by_cv, gold, system_key(comp_name), halves["all"])
        diag[comp_name] = {
            "ndcg": mean(v["ndcg"] for v in pc.values()),
            "p": mean(v["p"] for v in pc.values()),
            "missing": sum(r.get(comp_name) is None for r in comp["rows"]),
        }
    res["diagnostic"] = diag
    human = human_labels()
    res["human_check"] = {s: pairwise_agreement(by_cv, human, system_key(s, cfg)) for s in SYSTEMS}
    res["human_check"]["_pairs_labeled"] = len([p for p in human if p in gold])
    old = OUT / "eval.json"
    res["frozen_s5d08"] = json.loads(old.read_text())["summary"] if old.exists() else None
    res["per_cv"] = per
    EVAL_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    REPORT_MD.write_text(render_report(res, split), encoding="utf-8")
    print(render_report(res, split))
    return 0


def _f(v, nd=3):
    return "–" if v is None else f"{v:.{nd}f}".replace(".", ",")


def _ci(ci):
    return "–" if not ci else f"[{_f(ci[0])}; {_f(ci[1])}]"


def _p(p):
    return "–" if p is None else ("< 0,001" if p < 0.001 else _f(p, 3))


def render_report(res: dict, split: dict) -> str:
    m = res["meta"]
    lines = [
        "# EN-06 · S6-D04: BM25-only, vector-only, hybrid trên tập nhãn EN-04",
        "",
        f"Kho tin {m['corpus_size']} tin (dựng {m['built']}), ranker `{m['ranker_eval']}` "
        f"(trọng số K {m['weights']['K']}, M {m['weights']['M']}, E {m['weights']['E']}, "
        f"X {m['weights']['X']}), model `{m['embed_model']}`. Tập nhãn: pool {m['pool_built']}, "
        f"30 CV, 620 cặp; {m['closed_jobs']} tin đã đóng chấm theo nội dung lưu trong DB.",
        "",
        "Giao thức: mỗi hệ xếp lại CÙNG các tin đã có nhãn của từng CV (condensed list) → "
        "nDCG@10 (nhãn 0–3 làm gain) và P@10 (nhãn ≥ 2 là liên quan). Dev / test chia theo CV, "
        f"phân tầng theo nhóm nghề và nguồn (`config/en06_split.yaml`, seed {split['seed']}). "
        "Khoảng tin cậy 95% bootstrap theo CV; p = kiểm định hoán dấu ghép cặp theo CV.",
        "",
    ]
    t = res["tables"]["test"]
    best = max(t["systems"], key=lambda s: t["systems"][s]["ndcg"] or 0)
    hv = t["tests"]["hybrid_vs_vector"]
    sig = "có ý nghĩa thống kê" if (hv["p_ndcg"] or 1) < 0.05 else "chưa có ý nghĩa thống kê"
    lines += [
        f"**Kết luận (nửa test):** {NAMES[best]} cao nhất, nDCG@10 "
        f"{_f(t['systems'][best]['ndcg'])}, P@10 {_f(t['systems'][best]['p'])}. Hybrid "
        f"(ranker-v1.1) đạt {_f(t['systems']['hybrid']['ndcg'])}: kém vector "
        f"{_f(-hv['d_ndcg'])} nDCG@10 (p = {_p(hv['p_ndcg'])}, {sig}), ngang BM25. Với trọng số "
        "hiện tại, hybrid CHƯA tốt hơn từng hệ thành phần → S6-D05 tìm lại trọng số trên nửa dev.",
        "",
    ]
    titles = {"test": "Nửa test (15 CV) — số báo cáo EN-06", "dev": "Nửa dev (15 CV)",
              "all": "Cả 30 CV"}  # fmt: skip
    for half in ("test", "dev", "all"):
        t = res["tables"][half]
        lines += [
            f"## {titles[half]}",
            "",
            "| Hệ | nDCG@10 | KTC 95% | P@10 | KTC 95% |",
            "|---|---:|---|---:|---|",
        ]
        for s, v in t["systems"].items():
            lines.append(f"| {NAMES[s]} | {_f(v['ndcg'])} | {_ci(v['ndcg_ci'])} | {_f(v['p'])} "
                         f"| {_ci(v['p_ci'])} |")  # fmt: skip
        lines += ["", "| So sánh | Δ nDCG@10 | p | Δ P@10 | p |", "|---|---:|---:|---:|---:|"]
        for k, v in t["tests"].items():
            name = "Hybrid − " + ("BM25" if k.endswith("bm25") else "Vector")
            lines.append(f"| {name} | {_f(v['d_ndcg'])} | {_p(v['p_ndcg'])} | {_f(v['d_p'])} "
                         f"| {_p(v['p_p'])} |")  # fmt: skip
        lines.append("")
    lines += [
        "## Theo nhóm nghề của CV (cả 30 CV, nDCG@10 / P@10)",
        "",
        "| Nhóm nghề | Số CV | BM25 | Vector | Hybrid |",
        "|---|---:|---|---|---|",
    ]
    for f, v in res["family"].items():
        cells = " | ".join(f"{_f(v[s]['ndcg'])} / {_f(v[s]['p'], 2)}" for s in
                           ("bm25", "vector", "hybrid"))  # fmt: skip
        lines.append(f"| {FAMILY_VI.get(f, f)} | {v['cvs']} | {cells} |")
    dg = res["diagnostic"]
    lines += ["", "## Chẩn đoán: xếp chỉ bằng một thành phần (cả 30 CV)", "",
              "| Xếp theo | nDCG@10 | P@10 | Số cặp thiếu thành phần (/620) |",
              "|---|---:|---:|---:|"]  # fmt: skip
    for c, name in (("M", "M · khớp kỹ năng"), ("X", "X · kinh nghiệm")):
        lines.append(f"| {name} | {_f(dg[c]['ndcg'])} | {_f(dg[c]['p'])} | {dg[c]['missing']} |")
    lines += ["", "Hòa điểm xếp theo E. X bằng 1 ở phần lớn cặp nên thứ tự \"chỉ X\" thực chất là "
              "E sau khi đẩy tin thiếu kinh nghiệm xuống: không có nghĩa X một mình tốt. "
              "M là thành phần có trọng số lớn nhất (0,35) nhưng xếp kém nhất: ứng viên đầu tiên "
              "để S6-D05 chỉnh."]  # fmt: skip
    hc = res["human_check"]
    lines += ["", "## Phép kiểm phụ trên nhãn người", "",
              f"{hc['_pairs_labeled']} cặp có nhãn người (Tùng, Thịnh chấm chồng; Duy kiểm; bỏ "
              "nhãn < 5 giây). Trong cùng CV, với hai tin người chấm khác mức: hệ có xếp tin người "
              "chấm cao hơn lên trước không.", "",
              "| Hệ | Thứ tự đúng | Số cặp so |", "|---|---:|---:|"]  # fmt: skip
    for s in ("bm25", "vector", "hybrid"):
        lines.append(f"| {NAMES[s]} | {_f(hc[s]['accuracy'])} | {hc[s]['pairs']} |")
    if res.get("frozen_s5d08"):
        fz = res["frozen_s5d08"]
        lines += ["", "## Đối chiếu số S5-D08 (Top 10 đóng băng lúc dựng pool, 30 CV)", "",
                  "| Hệ | nDCG@10 |", "|---|---:|"]  # fmt: skip
        for s in ("bm25", "vector", "hybrid"):
            lines.append(f"| {NAMES[s]} | {_f(fz[s]['ndcg_at_10'])} |")
    lines += ["", "## Hạn chế", "",
              "- Nhãn chính do Claude chấm (kiểm bằng người: kappa người–Claude 0,62–0,66, "
              "người–người 0,752); Claude chấm theo nghĩa nên có thể nghiêng về vector.",
              "- 15 CV mỗi nửa: khoảng tin cậy rộng; chỉ kết luận khi p < 0,05.",
              "- Pool dựng từ Top 10 của chính 3 hệ (ranker-v1.1): xếp lại tập đã chấm đo khả "
              "năng xếp thứ tự, không đo khả năng tìm tin tốt ngoài pool.", ""]  # fmt: skip
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("components").set_defaults(fn=cmd_components)
    s = sub.add_parser("split")
    s.add_argument("--seed", type=int, default=422)
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_split)
    sub.add_parser("eval").set_defaults(fn=cmd_eval)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
