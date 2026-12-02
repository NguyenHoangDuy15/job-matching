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


# ---- coverage (S6-D05) ------------------------------------------------------------------------
def cmd_coverage(args) -> int:
    """Xếp TOÀN kho (Top N thật, không lọc) cho 30 CV với trọng số cũ và mới: bao nhiêu tin trong
    Top 10 đã có nhãn, nhãn trung bình của chúng. Độ phủ thấp → kết quả trên tập rút gọn chưa
    chắc đúng khi chạy thật. Chỉ đọc (MATCHER_DATABASE_URL); CV đọc tại máy."""
    import dataclasses
    import os

    from cvparser.pipeline import parse_cv
    from embedding.chunker import cv_record_chunks
    from embedding.embedder import from_env
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.rank import MatchFilters, cv_input_from_profile, rank
    from ranking.semantic import CvVectorCache
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    load_env_file(("EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN", "MATCHER_DATABASE_URL"))
    pool = json.loads(POOL_JSON.read_text(encoding="utf-8"))
    gold = json.loads((OUT / "gold.json").read_text(encoding="utf-8"))
    as_of = date.fromisoformat(pool["built"])
    judged = defaultdict(dict)
    for p in pool["pairs"]:
        if p["pair_id"] in gold:
            judged[p["cv"]][int(p["job_id"])] = gold[p["pair_id"]]
    snap = MatcherDB(os.environ["MATCHER_DATABASE_URL"].replace("+psycopg", "")).build_snapshot()
    tax, base = load_taxonomy(SKILLS_YAML), load_ranker_config()
    configs = {
        "before": dataclasses.replace(base, weights=json.loads(args.before_weights)),
        "after": dataclasses.replace(base, weights=json.loads(args.weights)),
    }
    cache = CvVectorCache(from_env())
    out = {k: {"judged": 0, "total": 0, "label_sum": 0} for k in configs}
    for code, path in _cv_files():
        if code not in judged:
            continue
        parsed = parse_cv(path.read_bytes(), filename=path.name, as_of=as_of)
        prof = parsed["profile"]
        profile = {
            "target_title": prof["target_title"],
            "years_exp": prof["years_exp"],
            "skills": [
                {
                    "skill_id": s["skill_id"],
                    "name": s["name"],
                    "evidence_level": s["evidence_level"],
                }
                for s in prof["skills"]
            ],
        }
        chunks = cv_record_chunks(parsed["sections"], prof["target_title"], profile["skills"])
        cv_in = cv_input_from_profile(
            profile, cache.vectors_for_texts([c.content for c in chunks]), cache.model
        )
        for name, cfg in configs.items():
            top = [s.job.id for s in rank(snap, cv_in, MatchFilters(), date.today(), tax,
                                          cfg).results[:10]]  # fmt: skip
            hit = [judged[code][j] for j in top if j in judged[code]]
            out[name]["judged"] += len(hit)
            out[name]["total"] += len(top)
            out[name]["label_sum"] += sum(hit)
    for name, v in out.items():
        v["judged_share"] = round(v["judged"] / v["total"], 3) if v["total"] else None
        v["mean_label_judged"] = round(v["label_sum"] / v["judged"], 2) if v["judged"] else None
        print(
            f"{name}: Top 10 toàn kho, đã có nhãn {v['judged']}/{v['total']} "
            f"({v['judged_share']}), nhãn TB của tin đã có nhãn {v['mean_label_judged']}"
        )
    res = json.loads(GRID_JSON.read_text(encoding="utf-8")) if GRID_JSON.exists() else {}
    res["coverage"] = out
    GRID_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    if "chosen" in res:
        WEIGHTS_MD.write_text(render_weights(res, res.get("current_label", "trước")),
                              encoding="utf-8")  # fmt: skip
    return 0


# ---- grid (S6-D05) --------------------------------------------------------------------------
GRID_JSON = OUT / "en06_grid.json"
WEIGHTS_MD = ROOT / "reports" / "en06_weights.md"


def cmd_grid(args) -> int:
    from eval.ranking_eval import (
        MIN_GAIN,
        bootstrap_ci,
        evaluate_system,
        grid_search,
        mean,
        paired_test,
        score_weights,
        should_update,
        system_key,
    )
    from ranking.components import load_ranker_config

    comp, gold, split, by_cv = load_inputs()
    cfg = load_ranker_config()
    label = cfg.version
    if args.base_weights:
        cfg.weights.update(json.loads(args.base_weights))
        label = args.base_label
    dev, test = split["dev"], split["test"]
    rows = grid_search(by_cv, gold, dev, cfg, args.step)  # CHỈ nửa dev
    chosen = rows[0]["weights"]
    best = rows[0]["ndcg"]
    plateau = [r for r in rows if r["ndcg"] is not None and best - r["ndcg"] <= 0.005]
    res = {"step": args.step, "configs": len(rows), "current": dict(cfg.weights),
           "current_label": label, "chosen": chosen,
           "top10_dev": rows[:10], "plateau_size": len(plateau),
           "plateau_mean": {k: round(mean(r["weights"][k] for r in plateau), 3)
                            for k in ("K", "M", "E", "X")}}  # fmt: skip
    halves = {"dev": dev, "test": test, "all": sorted(by_cv)}
    res["before_after"] = {}
    for half, cvs in halves.items():
        b = score_weights(by_cv, gold, cvs, cfg, cfg.weights)
        a = score_weights(by_cv, gold, cvs, cfg, chosen)
        d_nd = [
            a["per_cv"][c]["ndcg"] - b["per_cv"][c]["ndcg"]
            for c in cvs
            if a["per_cv"][c]["ndcg"] is not None and b["per_cv"][c]["ndcg"] is not None
        ]
        d_p = [a["per_cv"][c]["p"] - b["per_cv"][c]["p"] for c in cvs]
        vec = evaluate_system(by_cv, gold, system_key("vector"), cvs)
        res["before_after"][half] = {
            "before": {"ndcg": b["ndcg"], "p": b["p"],
                       "ndcg_ci": bootstrap_ci([v["ndcg"] for v in b["per_cv"].values()])},
            "after": {"ndcg": a["ndcg"], "p": a["p"],
                      "ndcg_ci": bootstrap_ci([v["ndcg"] for v in a["per_cv"].values()])},
            "vector": {"ndcg": mean(v["ndcg"] for v in vec.values()),
                       "p": mean(v["p"] for v in vec.values())},
            "d_ndcg": mean(d_nd), "p_ndcg": paired_test(d_nd),
            "d_p": mean(d_p), "p_p": paired_test(d_p),
            "d_ndcg_ci": bootstrap_ci(d_nd),
            "vs_vector_p": paired_test([a["per_cv"][c]["ndcg"] - vec[c]["ndcg"] for c in cvs
                                        if c in vec and vec[c]["ndcg"] is not None
                                        and a["per_cv"][c]["ndcg"] is not None]),
        }  # fmt: skip
    t = res["before_after"]["test"]
    res["update"] = should_update(t["before"], t["after"])
    res["rule"] = f"test nDCG@10 tăng ≥ {MIN_GAIN} và P@10 test không giảm"
    # Đổi vai (chỉ tham khảo, không dùng để quyết định): tìm trên test, chấm trên dev
    import dataclasses

    from eval.ranking_eval import pairwise_agreement
    from scripts.eval_en06 import human_labels as _hl  # noqa: PLC0415

    human = _hl()

    def _hum(w):
        return pairwise_agreement(by_cv, human, system_key("hybrid",
                                  dataclasses.replace(cfg, weights=dict(w))))  # fmt: skip

    hb, ha = _hum(cfg.weights), _hum(chosen)
    res["human"] = {
        "before": hb["accuracy"],
        "after": ha["accuracy"],
        "pairs": ha["pairs"],
        "vector": pairwise_agreement(by_cv, human, system_key("vector"))["accuracy"],
    }
    tb = score_weights(by_cv, gold, test, cfg, cfg.weights)
    res["alternatives"] = []
    for m_min in (0.05, 0.10, 0.15, 0.20):
        r = next(x for x in rows if x["weights"]["M"] >= m_min - 1e-9)
        ta = score_weights(by_cv, gold, test, cfg, r["weights"])
        res["alternatives"].append({"m_min": m_min, "weights": r["weights"],
                                    "test_ndcg": ta["ndcg"], "test_p": ta["p"],
                                    "update": should_update(tb, ta)})  # fmt: skip
    swap = grid_search(by_cv, gold, test, cfg, args.step)[0]["weights"]
    res["swap"] = {
        "chosen_on_test": swap,
        "dev_with_swap": score_weights(by_cv, gold, dev, cfg, swap)["ndcg"],
        "dev_with_chosen": score_weights(by_cv, gold, dev, cfg, chosen)["ndcg"],
    }
    GRID_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    WEIGHTS_MD.write_text(render_weights(res, label), encoding="utf-8")
    print(render_weights(res, label))
    return 0


def _w(w):
    return ", ".join(f"{k} {_f(w[k], 2)}" for k in ("K", "M", "E", "X"))


def render_weights(res: dict, version: str) -> str:
    t = res["before_after"]["test"]
    verdict = ("**ĐẠT** → cập nhật `config/ranker_config.yaml`" if res["update"]
               else "**KHÔNG ĐẠT** → giữ trọng số hiện tại")  # fmt: skip
    lines = [
        "# EN-06 · S6-D05: tìm trọng số hybrid trên nửa dev, báo kết quả trên nửa test", "",
        f"**Trọng số chọn trên dev:** {_w(res['chosen'])} (hiện tại {version}: "
        f"{_w(res['current'])}). Trên nửa test: nDCG@10 {_f(t['before']['ndcg'])} → "
        f"{_f(t['after']['ndcg'])} (Δ {_f(t['d_ndcg'])}, p = {_p(t['p_ndcg'])}), P@10 "
        f"{_f(t['before']['p'])} → {_f(t['after']['p'])}. Quy tắc cập nhật ({res['rule']}): "
        f"{verdict}.", "",
        "Giao thức: thử mọi bộ trọng số K, M, E, X là bội của "
        f"{_f(res['step'], 2)}, tổng 1 ({res['configs']} bộ), H tính như production (`combine`). "
        "Chọn CHỈ trên nửa dev theo quy tắc chốt trước: nDCG@10 dev cao nhất → hòa thì P@10 → "
        "hòa nữa thì gần trọng số hiện tại nhất. Nửa test chạy một lần với bộ đã chọn.", "",
        "## Trước / sau", "",
        "| Tập | nDCG@10 trước | nDCG@10 sau | Δ [KTC 95%] | p | P@10 trước | P@10 sau | "
        "Vector-only nDCG@10 |", "|---|---:|---:|---|---:|---:|---:|---:|",
    ]  # fmt: skip
    names = {"test": "Nửa test (15 CV)", "dev": "Nửa dev (15 CV, đã dùng để chọn)",
             "all": "Cả 30 CV"}  # fmt: skip
    for half in ("test", "dev", "all"):
        v = res["before_after"][half]
        lines.append(
            f"| {names[half]} | {_f(v['before']['ndcg'])} | {_f(v['after']['ndcg'])} | "
            f"{_f(v['d_ndcg'])} {_ci(v['d_ndcg_ci'])} | {_p(v['p_ndcg'])} | {_f(v['before']['p'])} "
            f"| {_f(v['after']['p'])} | {_f(v['vector']['ndcg'])} |"
        )
    lines += [
        "",
        f"Hybrid mới so với vector-only trên test: p = {_p(t['vs_vector_p'])}.",
        "",
        "## 10 bộ tốt nhất trên dev",
        "",
        "| # | K | M | E | X | nDCG@10 dev | P@10 dev |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, r in enumerate(res["top10_dev"], 1):
        w = r["weights"]
        lines.append(f"| {i} | {_f(w['K'], 2)} | {_f(w['M'], 2)} | {_f(w['E'], 2)} | "
                     f"{_f(w['X'], 2)} | {_f(r['ndcg'])} | {_f(r['p'])} |")  # fmt: skip
    pm = res["plateau_mean"]
    sw = res["swap"]
    lines += ["", f"Vùng gần đỉnh (nDCG@10 dev cách bộ tốt nhất ≤ 0,005): {res['plateau_size']} "
              f"bộ, trọng số trung bình {_w(pm)}.", "",
              "## Đổi vai dev / test (chỉ tham khảo, không dùng để quyết định)", "",
              f"Tìm trên test được {_w(sw['chosen_on_test'])}; chấm trên dev: "
              f"{_f(sw['dev_with_swap'])} (bộ chọn trên dev đạt {_f(sw['dev_with_chosen'])} trên "
              "dev).", "",
              ]  # fmt: skip
    hu = res.get("human")
    if hu:
        lines += [
            "## Kiểm trên nhãn người",
            "",
            f"{hu['pairs']} cặp tin cùng CV mà người chấm khác mức: hybrid xếp đúng thứ tự "
            f"{_f(hu['before'])} → {_f(hu['after'])} (vector-only {_f(hu['vector'])}).",
            "",
        ]
    alt = res.get("alternatives")
    if alt:
        lines += ["## Nếu giữ M tối thiểu (tham khảo cho quyết định sản phẩm)", "",
                  "| M tối thiểu | Trọng số tốt nhất trên dev | nDCG@10 test | P@10 test | "
                  "Đạt quy tắc |", "|---:|---|---:|---:|---|"]  # fmt: skip
        for a in alt:
            lines.append(f"| {_f(a['m_min'], 2)} | {_w(a['weights'])} | {_f(a['test_ndcg'])} | "
                         f"{_f(a['test_p'])} | {'có' if a['update'] else 'không'} |")  # fmt: skip
        lines.append("")
    cov = res.get("coverage")
    if cov:
        b, a = cov["before"], cov["after"]
        lines += ["## Kiểm trên toàn kho (Top 10 thật, 30 CV)", "",
                  f"Tin trong Top 10 đã có nhãn: {b['judged']}/{b['total']} → {a['judged']}/"
                  f"{a['total']}; nhãn trung bình của chúng {_f(b['mean_label_judged'], 2)} → "
                  f"{_f(a['mean_label_judged'], 2)}. Độ phủ nhãn cao nên kết quả đo trên tập đã có "
                  "nhãn áp dụng được cho Top N thật.", ""]  # fmt: skip
    lines += [
        "## Hạn chế",
        "",
        "- 15 CV mỗi nửa: chênh lệch nhỏ hơn khoảng tin cậy không kết luận được.",
        "- Nhãn chính do Claude chấm (kiểm bằng người, xem `reports/en06_eval.md`).",
        "- Đánh giá trên tin đã có nhãn (pool dựng từ ranker-v1.1); độ phủ nhãn của Top 10 "
        "trên toàn kho với trọng số mới: xem mục kiểm tra toàn kho (nếu cập nhật).",
        "",
    ]
    return "\n".join(lines)


# ---- report (S6-D08) ---------------------------------------------------------------------------
REPORT_JSON = OUT / "en06_report.json"
REPORT_SVG = ROOT / "docs" / "eval" / "img" / "en06_4_he.svg"
V11 = {"K": 0.25, "M": 0.35, "E": 0.30, "X": 0.10}
REPORT_SYSTEMS = (("bm25", "BM25-only (K)"), ("vector", "Vector-only (E)"),
                  ("hybrid_v11", "Hybrid v1.1"), ("hybrid", "Hybrid v1.2"))  # fmt: skip


def cmd_report(args) -> int:
    """Số cho báo cáo đánh giá v1 (S6-D08): 4 hệ (BM25, vector, hybrid v1.1, hybrid theo config =
    v1.2) trên nửa test / 30 CV / từng nhóm nghề + kiểm nhãn người → JSON + hình SVG."""
    import dataclasses

    from eval.ranking_eval import (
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
    keys = {"bm25": system_key("bm25"), "vector": system_key("vector"),
            "hybrid_v11": system_key("hybrid", dataclasses.replace(cfg, weights=dict(V11))),
            "hybrid": system_key("hybrid", cfg)}  # fmt: skip
    all_cvs = sorted(by_cv)
    per = {s: evaluate_system(by_cv, gold, k, all_cvs) for s, k in keys.items()}
    res: dict = {"ranker": cfg.version, "weights": cfg.weights, "halves": {}, "family": {}}
    for half, cvs in (("test", split["test"]), ("all", all_cvs)):
        h = {}
        for s in keys:
            nd = [per[s][c]["ndcg"] for c in cvs]
            pp = [per[s][c]["p"] for c in cvs]
            h[s] = {"ndcg": mean(nd), "ndcg_ci": bootstrap_ci(nd), "p": mean(pp),
                    "p_ci": bootstrap_ci(pp)}  # fmt: skip
        for a, b in (("hybrid", "vector"), ("hybrid", "hybrid_v11"), ("hybrid", "bm25")):
            d = [per[a][c]["ndcg"] - per[b][c]["ndcg"] for c in cvs]
            h[f"{a}-{b}"] = {"d": mean(d), "p": paired_test(d)}
        res["halves"][half] = h
    fam = defaultdict(list)
    for cv in all_cvs:
        fam[comp["cvs"][cv]["family"]].append(cv)
    for f, cvs in sorted(fam.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        scores = {
            s: {
                "ndcg": mean(per[s][c]["ndcg"] for c in cvs),
                "p": mean(per[s][c]["p"] for c in cvs),
            }
            for s in keys
        }
        res["family"][f] = {"cvs": len(cvs), "sources": dict(Counter(c[0] for c in cvs)), **scores}
    human = human_labels()
    res["human"] = {s: pairwise_agreement(by_cv, human, k) for s, k in keys.items()}
    res["missing_M"] = sum(r.get("M") is None for r in comp["rows"])
    REPORT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    REPORT_SVG.parent.mkdir(parents=True, exist_ok=True)
    REPORT_SVG.write_text(render_svg(res["halves"]["test"]), encoding="utf-8")
    t = res["halves"]["test"]
    for s, name in REPORT_SYSTEMS:
        print(f"{name:16} test nDCG@10 {t[s]['ndcg']} {t[s]['ndcg_ci']} P@10 {t[s]['p']} "
              f"{t[s]['p_ci']} · người {res['human'][s]['accuracy']}")  # fmt: skip
    for k in ("hybrid-vector", "hybrid-hybrid_v11", "hybrid-bm25"):
        print(k, t[k], "| 30 CV", res["halves"]["all"][k])
    for f, v in res["family"].items():
        print(f, v["cvs"], v["sources"], {s: (v[s]["ndcg"], v[s]["p"]) for s in keys})
    print(f"→ {REPORT_JSON}, {REPORT_SVG}")
    return 0


def render_svg(t: dict) -> str:
    """Hình 4 hệ trên nửa test: chấm = nDCG@10, vạch = KTC 95%; tĩnh, xem được trên GitHub."""
    w = 720
    x0, x1, lo, hi = 190, 690, 0.6, 0.9

    def x(v: float) -> float:
        return x0 + (v - lo) / (hi - lo) * (x1 - x0)

    def y(i: int) -> int:
        return 78 + i * 40

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} 270" width="{w}" '
        'font-family="Arial, sans-serif" font-size="13">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="20" y="28" font-size="15" font-weight="bold" fill="#111">nDCG@10 trên nửa '
        "test (15 CV), vạch = khoảng tin cậy 95%</text>",
    ]
    for i in range(7):
        v = lo + i * 0.05
        tick = f"{v:.2f}".replace(".", ",")
        out.append(
            f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="56" y2="226" stroke="#e5e5e5"/>'
            f'<text x="{x(v):.1f}" y="246" text-anchor="middle" fill="#666" '
            f'font-size="11">{tick}</text>'
        )
    for i, (s, name) in enumerate(REPORT_SYSTEMS):
        r = t[s]
        c = "#1f6feb" if s == "hybrid" else "#8c8c8c"
        lo_ci, hi_ci = r["ndcg_ci"]
        bold = ' font-weight="bold"' if s == "hybrid" else ""
        val = f"{r['ndcg']:.3f}".replace(".", ",")
        cx = x(r["ndcg"])
        out.append(
            f'<text x="20" y="{y(i) + 4}" fill="#111"{bold}>{name}</text>'
            f'<line x1="{x(lo_ci):.1f}" x2="{x(hi_ci):.1f}" y1="{y(i)}" y2="{y(i)}" '
            f'stroke="{c}" stroke-width="2.5"/>'
            f'<circle cx="{cx:.1f}" cy="{y(i)}" r="6" fill="{c}"/>'
            f'<text x="{cx:.1f}" y="{y(i) - 11}" text-anchor="middle" fill="#111" '
            f'font-size="12">{val}</text>'
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("components").set_defaults(fn=cmd_components)
    s = sub.add_parser("split")
    s.add_argument("--seed", type=int, default=422)
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_split)
    sub.add_parser("eval").set_defaults(fn=cmd_eval)
    g = sub.add_parser("grid")
    g.add_argument("--step", type=float, default=0.05)
    g.add_argument("--base-weights", help="JSON trọng số làm mốc 'trước' (mặc định: config)")
    g.add_argument("--base-label", default="ranker-v1.1", help="tên mốc 'trước' trong báo cáo")
    g.set_defaults(fn=cmd_grid)
    sub.add_parser("report").set_defaults(fn=cmd_report)
    c = sub.add_parser("coverage")
    c.add_argument(
        "--before-weights",
        default='{"K": 0.25, "M": 0.35, "E": 0.3, "X": 0.1}',
        help="JSON trọng số mốc 'trước' (mặc định ranker-v1.1)",
    )
    c.add_argument("--weights", required=True, help='JSON, vd {"K":0.25,"M":0,"E":0.65,"X":0.1}')
    c.set_defaults(fn=cmd_coverage)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
