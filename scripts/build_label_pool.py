"""EN-04 / S4-D08: pool 30 CV × tin tuyển dụng để gán nhãn mức phù hợp 0–3 (hướng dẫn v1).

    # 1. Tạo pool: 30 CV → Top 10 theo BM25 (K), vector (E), hybrid (H) → gộp, đóng băng tin
    uv run python scripts/build_label_pool.py build
    # 2. Chia cặp cho người gán nhãn (~10% cặp chấm chồng để đo kappa) → file HTML mỗi người
    uv run python scripts/build_label_pool.py assign --annotators duy tung thinh
    # 3. Mở data/eval/label_pool/label_<tên>.html, bấm 0/1/2/3, cuối buổi bấm "Tải JSONL", bỏ file
    #    labels_<tên>.jsonl vào data/eval/label_pool/labels/
    uv run python scripts/build_label_pool.py merge    # tiến độ (% cặp), kappa, kiểm dữ liệu
    # 4. Trên các CV đã chấm đủ: nDCG@10 của BM25 / vector / hybrid (S5-D08)
    uv run python scripts/build_label_pool.py eval
    # 5. Kiểm nhãn Claude bằng người: trang trống nhãn 62 cặp chấm chồng (Tùng, Thịnh) + 60 cặp
    #    kiểm (Duy); JSONL người chấm bỏ vào data/eval/label_pool/labels_human/ rồi
    uv run python scripts/build_label_pool.py check-pages
    uv run python scripts/build_label_pool.py agree     # kappa người–người, người–Claude

Nguồn 30 CV (thư mục data/ không lên git):
  r01–r10  CV thật đã xin phép (data/cv_real/, cùng bộ S3-D06)
  f01–f10  CV mẫu giả (tests/fixtures/cv/samples/)
  s01–s10  CV giả lập bù nhóm thiếu (tests/fixtures/cv/pool_personas.yaml → PDF)
Người gán nhãn KHÔNG thấy điểm, thứ hạng hay nguồn nào gợi ý cặp (quy tắc 13); thứ tự xáo
ngẫu nhiên theo seed. CV hiển thị là văn bản ĐÃ che PII.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

OUT = ROOT / "data" / "eval" / "label_pool"
POOL_JSON = OUT / "pool.json"
LABELS_DIR = OUT / "labels"
REPORT_MD = ROOT / "reports" / "en04_label_progress.md"
HUMAN_DIR = OUT / "labels_human"  # nhãn người chấm để kiểm (tách khỏi nhãn Claude ở labels/)
HUMAN_REPORT = ROOT / "reports" / "en04_human_check.md"
AUDIT_N = 60  # số cặp người kiểm nhãn Claude
MIN_CHECK_N = 30  # dưới số cặp này kappa dao động quá rộng, không dùng để kết luận
PERSONAS = ROOT / "tests" / "fixtures" / "cv" / "pool_personas.yaml"
SOURCES = {
    "r": ROOT / "data" / "cv_real",
    "f": ROOT / "tests" / "fixtures" / "cv" / "samples",
    "s": OUT / "cv_sim",
}
TOP = 10
SEED = 404  # EN-04
MIN_JD_CHARS = 80  # hướng dẫn v1: tin chỉ có tiêu đề bỏ khỏi pool
LABEL_KEYS = ("0", "1", "2", "3")
METHODS = ("bm25", "vector", "hybrid")
FAST_MS = 5000  # chấm một cặp dưới 5 giây: khả năng chưa đọc kỹ (S5-D08)


# ---- Thuần (có test) ------------------------------------------------------------------
def merge_sources(lists: dict[str, list[int]]) -> dict[int, dict[str, int]]:
    """{nguồn: [job_id theo thứ hạng]} → {job_id: {nguồn: hạng 1-based}}, giữ thứ tự gặp đầu."""
    out: dict[int, dict[str, int]] = {}
    for src, ids in lists.items():
        for rank, jid in enumerate(ids, 1):
            out.setdefault(jid, {})[src] = rank
    return out


def make_pairs(per_cv: dict[str, dict[int, dict[str, int]]], seed: int = SEED) -> list[dict]:
    """Cặp (cv, job) xáo thứ tự ổn định theo seed; `sources` chỉ dùng khi tính nDCG, không hiện."""
    pairs = [
        {"pair_id": f"{cv}-{jid}", "cv": cv, "job_id": jid, "sources": srcs}
        for cv, jobs in sorted(per_cv.items())
        for jid, srcs in sorted(jobs.items())
    ]
    random.Random(seed).shuffle(pairs)
    return pairs


def assign(pairs: list[dict], annotators: list[str], overlap: float = 0.1, seed: int = SEED):
    """Chia đều theo CV (một người đọc trọn một CV, đỡ đổi ngữ cảnh) + `overlap` phần cặp giao
    thêm cho người kế tiếp để đo đồng thuận. Trả {người: [pair_id]}."""
    by_cv: dict[str, list[str]] = defaultdict(list)
    for p in pairs:
        by_cv[p["cv"]].append(p["pair_id"])
    cvs = sorted(by_cv)
    random.Random(seed).shuffle(cvs)
    load = {a: 0 for a in annotators}
    out: dict[str, list[str]] = {a: [] for a in annotators}
    owner: dict[str, str] = {}
    for cv in cvs:  # CV đông cặp giao cho người đang ít việc nhất
        a = min(annotators, key=lambda x: (load[x], annotators.index(x)))
        out[a] += by_cv[cv]
        load[a] += len(by_cv[cv])
        for pid in by_cv[cv]:
            owner[pid] = a
    if len(annotators) > 1 and overlap > 0:
        ids = [p["pair_id"] for p in pairs]
        extra = random.Random(seed + 1).sample(ids, max(1, round(len(ids) * overlap)))
        for pid in extra:
            nxt = annotators[(annotators.index(owner[pid]) + 1) % len(annotators)]
            out[nxt].append(pid)
    # Thứ tự chấm (S5-D08): cặp chấm chồng TRƯỚC (có kappa sớm dù dừng giữa chừng), rồi gom
    # theo CV (dừng ở 50% vẫn có CV chấm đủ để tính nDCG@10). Thứ tự CV và thứ tự cặp trong CV
    # vẫn theo xáo trộn của make_pairs: người gán không suy ra được hạng hay nguồn (quy tắc 13).
    order = {p["pair_id"]: i for i, p in enumerate(pairs)}
    cv_of = {p["pair_id"]: p["cv"] for p in pairs}
    first_seen: dict[str, int] = {}
    for p in pairs:
        first_seen.setdefault(p["cv"], order[p["pair_id"]])
    plan = {}
    for a, ids in out.items():
        own = {pid for pid in ids if owner[pid] == a}
        plan[a] = sorted(ids, key=lambda pid, own=own: (
            pid in own, first_seen[cv_of[pid]] if pid in own else 0, order[pid]))  # fmt: skip
    return plan


def cohen_kappa(a: list[int], b: list[int], weights: str | None = None) -> float | None:
    """Kappa của Cohen trên thang 0–3; weights='quadratic' cho kappa có trọng số."""
    if not a or len(a) != len(b):
        return None
    k = 4
    w = [[((i - j) ** 2 / (k - 1) ** 2) if weights == "quadratic" else float(i != j)
          for j in range(k)] for i in range(k)]  # fmt: skip
    n = len(a)
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b, strict=True):
        obs[x][y] += 1 / n
    pa = [sum(obs[i]) for i in range(k)]
    pb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    do = sum(w[i][j] * obs[i][j] for i in range(k) for j in range(k))
    de = sum(w[i][j] * pa[i] * pb[j] for i in range(k) for j in range(k))
    return 1.0 if de == 0 else round(1 - do / de, 3)


def merge_labels(rows: list[dict], pair_ids: set[str], cv_of: dict[str, str] | None = None) -> dict:
    """Nhãn mới nhất của mỗi (người, cặp) → tiến độ, phân bố, kappa trên cặp chấm chồng, kiểm
    dữ liệu vào (cặp lạ, nhãn lạ, chấm quá nhanh) và cặp lệch ≥ 2 bậc cần bàn lại."""
    latest: dict[tuple[str, str], dict] = {}
    issues: Counter = Counter()
    for r in sorted(rows, key=lambda r: r.get("ts", "")):
        if r.get("pair_id") not in pair_ids:
            issues["cap_khong_thuoc_pool"] += 1
        elif str(r.get("label")) not in LABEL_KEYS:
            issues["nhan_ngoai_0_3"] += 1
        elif not r.get("annotator"):
            issues["thieu_nguoi_gan"] += 1
        else:
            latest[(r["annotator"], r["pair_id"])] = r
    fast = sum(1 for r in latest.values() if isinstance(r.get("ms"), int | float)
               and r["ms"] < FAST_MS)  # fmt: skip
    by_pair: dict[str, dict[str, int]] = defaultdict(dict)
    for (who, pid), r in latest.items():
        by_pair[pid][who] = int(r["label"])
    a, b = [], []
    by_duo: dict[str, tuple[list, list]] = defaultdict(lambda: ([], []))
    disagree = []
    for pid, votes in sorted(by_pair.items()):
        if len(votes) >= 2:
            (n1, x), (n2, y) = sorted(votes.items())[:2]
            a.append(x)
            b.append(y)
            by_duo[f"{n1}–{n2}"][0].append(x)
            by_duo[f"{n1}–{n2}"][1].append(y)
            if abs(x - y) >= 2:
                disagree.append({"pair_id": pid, **votes})
    per_person = Counter(who for who, _ in latest)
    dist = Counter(min(v.values()) for v in by_pair.values())  # bất đồng: lấy nhãn thấp (quy tắc 1)
    return {
        "pairs_total": len(pair_ids),
        "pairs_labeled": len(by_pair),
        "pct": round(100 * len(by_pair) / len(pair_ids), 1) if pair_ids else 0.0,
        "per_annotator": dict(sorted(per_person.items())),
        "label_dist": {k: dist.get(int(k), 0) for k in LABEL_KEYS},
        "overlap_pairs": len(a),
        "kappa": cohen_kappa(a, b),
        "kappa_quadratic": cohen_kappa(a, b, "quadratic"),
        "kappa_by_pair": {
            k: {"n": len(x), "kappa_quadratic": cohen_kappa(x, y, "quadratic")}
            for k, (x, y) in sorted(by_duo.items())
        },  # fmt: skip
        "disagree_2plus": disagree,
        "fast_labels": fast,
        "issues": dict(issues),
        "cvs_complete": _complete_cvs(set(by_pair), pair_ids, cv_of) if cv_of else [],
        "gold": {pid: min(v.values()) for pid, v in by_pair.items()},
    }


def _complete_cvs(labeled: set[str], pair_ids: set[str], cv_of: dict[str, str]) -> list[str]:
    """CV mà mọi cặp trong pool đều đã có nhãn (đủ để tính nDCG@10)."""
    need: dict[str, set[str]] = defaultdict(set)
    for pid in pair_ids:
        need[cv_of[pid]].add(pid)
    return sorted(cv for cv, ids in need.items() if ids <= labeled)


def overlap_ids(pairs: list[dict], plan: dict[str, list[str]]) -> list[str]:
    """Cặp được giao cho ≥ 2 người (cặp chấm chồng), giữ thứ tự xáo của pool."""
    n = Counter(pid for ids in plan.values() for pid in ids)
    return [p["pair_id"] for p in pairs if n[p["pair_id"]] >= 2]


def audit_sample(pairs: list[dict], exclude: set[str], n: int = AUDIT_N,
                 seed: int = SEED + 2) -> list[str]:  # fmt: skip
    """`n` cặp ngẫu nhiên ngoài `exclude` để người kiểm nhãn Claude; trả theo thứ tự gom CV."""
    pool = [p for p in pairs if p["pair_id"] not in exclude]
    pick = random.Random(seed).sample(pool, min(n, len(pool)))
    first = {}
    for i, p in enumerate(pairs):
        first.setdefault(p["cv"], i)
    order = {p["pair_id"]: i for i, p in enumerate(pairs)}
    return [p["pair_id"] for p in sorted(pick, key=lambda p: (first[p["cv"]], order[p["pair_id"]]))]


def drop_fast(rows: list[dict], min_ms: int = FAST_MS) -> tuple[list[dict], dict[str, int]]:
    """Bỏ nhãn chấm dưới `min_ms` (chưa kịp đọc CV và JD); trả (nhãn giữ lại, {người: số bỏ})."""
    kept, dropped = [], Counter()
    for r in rows:
        if isinstance(r.get("ms"), int | float) and r["ms"] < min_ms:
            dropped[r.get("annotator", "?")] += 1
        else:
            kept.append(r)
    return kept, dict(dropped)


def _latest(rows: list[dict]) -> dict[str, dict[str, int]]:
    """{người: {cặp: nhãn}} lấy nhãn mới nhất; bỏ dòng nhãn lạ hoặc thiếu người."""
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for r in sorted(rows, key=lambda r: r.get("ts", "")):
        if str(r.get("label")) in LABEL_KEYS and r.get("annotator") and r.get("pair_id"):
            out[r["annotator"]][r["pair_id"]] = int(r["label"])
    return out


def agreement(human_rows: list[dict], proxy: dict[str, int]) -> dict:
    """Kappa người–người trên cặp chung và kappa từng người với nhãn Claude (`proxy`)."""

    def stats(x: dict[str, int], y: dict[str, int]) -> dict:
        ids = sorted(set(x) & set(y))
        a, b = [x[i] for i in ids], [y[i] for i in ids]
        return {
            "n": len(ids),
            "kappa": cohen_kappa(a, b),
            "kappa_quadratic": cohen_kappa(a, b, "quadratic"),
            "exact": round(sum(u == v for u, v in zip(a, b, strict=True)) / len(ids), 3)
            if ids
            else None,
            "mean_diff": round(sum(u - v for u, v in zip(a, b, strict=True)) / len(ids), 2)
            if ids
            else None,
            "disagree_2plus": [i for i, u, v in zip(ids, a, b, strict=True) if abs(u - v) >= 2],
        }

    people = _latest(human_rows)
    names = sorted(people)
    duos = {f"{p}–{q}": stats(people[p], people[q])
            for i, p in enumerate(names) for q in names[i + 1:]}  # fmt: skip
    vs_claude = {p: stats(people[p], proxy) for p in names}
    return {"labels": {p: len(v) for p, v in people.items()},
            "human_human": {k: v for k, v in duos.items() if v["n"]},
            "human_claude": vs_claude}  # fmt: skip


def evaluate(pool_pairs: list[dict], gold: dict[str, int], cvs: list[str], k: int = TOP) -> dict:
    """nDCG@k và tỷ lệ tin phù hợp (nhãn ≥ 2) trong Top k của BM25 / vector / hybrid, trên các CV
    đã chấm đủ. Thứ tự lý tưởng dựng từ mọi tin đã chấm của CV đó (pool gộp 3 nguồn)."""
    from ranking.metrics import ndcg_at_k

    by_cv: dict[str, list[dict]] = defaultdict(list)
    for p in pool_pairs:
        if p["cv"] in cvs:
            by_cv[p["cv"]].append(p)
    per_cv: dict[str, dict] = {}
    for cv, ps in sorted(by_cv.items()):
        judged = [gold[p["pair_id"]] for p in ps]
        row = {}
        for m in METHODS:
            ranked = sorted((p for p in ps if m in p["sources"]), key=lambda p: p["sources"][m])
            gains = [gold[p["pair_id"]] for p in ranked][:k]
            row[m] = {"ndcg": ndcg_at_k(gains, judged, k),
                      "good": sum(g >= 2 for g in gains), "n": len(gains)}  # fmt: skip
        per_cv[cv] = row
    summary = {}
    for m in METHODS:
        vals = [r[m]["ndcg"] for r in per_cv.values() if r[m]["ndcg"] is not None]
        n_ret = sum(r[m]["n"] for r in per_cv.values())
        summary[m] = {
            "ndcg_at_10": round(sum(vals) / len(vals), 3) if vals else None,
            "good_share": round(sum(r[m]["good"] for r in per_cv.values()) / n_ret, 3)
            if n_ret
            else None,
            "cvs": len(vals),
        }
    return {"summary": summary, "per_cv": per_cv}


def jd_text(doc) -> str:
    parts = [("Yêu cầu", doc.requirements), ("Ưu tiên", doc.preferred),
             ("Mô tả", doc.description)]  # fmt: skip
    body = "\n\n".join(f"## {h}\n{t.strip()}" for h, t in parts if t and t.strip())
    return body or (doc.jd_text or "").strip()


# ---- Lệnh build ----------------------------------------------------------------------
def _cv_files() -> list[tuple[str, Path]]:
    """30 CV: (mã, đường dẫn). Mã ổn định theo thứ tự tên file trong từng nguồn."""
    import yaml

    from scripts.make_cv_samples import FONTS, make_pdf_1col

    SOURCES["s"].mkdir(parents=True, exist_ok=True)
    font = next((f for f in FONTS if Path(f).exists()), None)
    personas = yaml.safe_load(PERSONAS.read_text(encoding="utf-8"))
    for key, p in personas.items():
        target = SOURCES["s"] / f"{key}.pdf"
        if not target.exists():
            p = {**p, "sections": [tuple(s) for s in p["sections"]]}
            target.write_bytes(make_pdf_1col(p, font))
    out = []
    for prefix, folder in SOURCES.items():
        files = sorted(f for f in folder.glob("*") if f.suffix.lower() in (".pdf", ".docx"))
        out += [(f"{prefix}{i:02d}", f) for i, f in enumerate(files, 1)]
    return out


def cmd_build(args) -> int:
    import numpy as np

    from api.match import cv_chunk_list
    from cvparser.pipeline import parse_cv
    from embedding.embedder import from_env
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.rank import CvInput, MatchFilters, allowed_jobs, rank
    from ranking.semantic import CvVectorCache
    from retrieval.bm25 import load_open_jobs, query_from_profile
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    load_env_file(("EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN", args.dsn_env))
    import os

    dsn = (os.environ.get(args.dsn_env) or "").replace("+psycopg", "")
    if not dsn:
        print(f"thiếu {args.dsn_env} (.env)")
        return 2
    embedder = from_env()
    if embedder is None:
        print("thiếu khóa Workers AI: không có nguồn vector")
        return 2
    db = MatcherDB(dsn)  # phiên chỉ đọc (default_transaction_read_only=on)
    snap = db.build_snapshot()
    with db.connect() as conn:
        docs = {d.id: d for d in load_open_jobs(conn)}
        seniority = dict(conn.execute(
            "select id, seniority::text from core.jobs where id = any(%s)", (list(docs),)
        ).fetchall())  # fmt: skip
    today = date.fromisoformat(args.as_of) if args.as_of else date.today()
    usable = {j for j, d in docs.items() if len(jd_text(d)) >= MIN_JD_CHARS} & set(snap.jobs)
    allowed = allowed_jobs(snap, MatchFilters(), today) & usable
    print(f"kho: {snap.corpus_size} tin · đủ nội dung để chấm: {len(allowed)}")
    cache = CvVectorCache(embedder)
    tax, cfg = load_taxonomy(SKILLS_YAML), load_ranker_config()
    cvs, per_cv, mapping = {}, {}, []
    for code, path in _cv_files():
        parsed = parse_cv(path.read_bytes(), filename=path.name, as_of=today)
        if parsed["status"] == "failed":
            print(f"  {code}: bỏ (không đọc được: {parsed['error']['code']})")
            continue
        prof = parsed["profile"]
        skills = [{"skill_id": s["skill_id"], "name": s["name"],
                   "evidence_level": s["evidence_level"]} for s in prof["skills"]]  # fmt: skip
        cv = {"sections": parsed["sections"], "target_title": prof["target_title"],
              "skills": skills}  # fmt: skip
        vecs = np.asarray(cache.vectors_for_texts([c.content for c in cv_chunk_list(cv)]))
        cv_in = CvInput({s["skill_id"]: s["evidence_level"] for s in skills},
                        {s["skill_id"]: s["name"] for s in skills}, prof["years_exp"],
                        query_from_profile(cv), vecs, cache.model)  # fmt: skip
        kw = snap.keyword.score(cv_in.query_tokens) if cv_in.query_tokens else None
        sem = snap.semantic.score(vecs, model=cache.model)
        lists = {
            "bm25": [j for j, _ in snap.keyword.top_k(kw, TOP, allowed)] if kw else [],
            "vector": [j for j, _ in snap.semantic.top_k(sem, TOP, allowed)],
            "hybrid": [s.job.id for s in rank(snap, cv_in, MatchFilters(), today, tax, cfg).results
                       if s.job.id in allowed][:TOP],
        }  # fmt: skip
        per_cv[code] = merge_sources(lists)
        cvs[code] = {"text": parsed["text_redacted"], "title": prof["target_title"],
                     "years_exp": prof["years_exp"], "source": code[0]}  # fmt: skip
        mapping.append({"cv": code, "file": str(path.relative_to(ROOT))})
        print(f"  {code}: {prof['target_title']!r} · {len(per_cv[code])} tin "
              f"(BM25 {len(lists['bm25'])}, vector {len(lists['vector'])}, "
              f"hybrid {len(lists['hybrid'])})")  # fmt: skip
    pairs = make_pairs(per_cv)
    job_ids = sorted({p["job_id"] for p in pairs})
    jobs = {}
    for jid in job_ids:
        m = snap.jobs[jid]
        jobs[str(jid)] = {
            "title": m.title, "company": m.company, "seniority": seniority.get(jid),
            "years_exp_min": m.years_exp_min, "work_mode": m.work_mode,
            "provinces": list(m.province_names), "text": jd_text(docs[jid]),
            "url": f"https://jobmatch-web.dtt-jobmatch.workers.dev/viec-lam/{m.public_id}",
        }  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    POOL_JSON.write_text(json.dumps({
        "built": today.isoformat(), "seed": SEED, "top": TOP, "corpus_size": snap.corpus_size,
        "cvs": cvs, "jobs": jobs, "pairs": pairs,
    }, ensure_ascii=False, indent=1), encoding="utf-8")  # fmt: skip
    with (OUT / "_map.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["cv", "file"])
        w.writeheader()
        w.writerows(mapping)
    src = Counter(len(p["sources"]) for p in pairs)
    print(f"\n→ {POOL_JSON}: {len(cvs)} CV · {len(pairs)} cặp · {len(jobs)} tin · "
          f"cặp do 1/2/3 nguồn gợi ý: {src[1]}/{src[2]}/{src[3]}")  # fmt: skip
    return 0


# ---- Lệnh assign: trang HTML gán nhãn --------------------------------------------------
def render_html(annotator: str, pool: dict, pair_ids: list[str], guide: str) -> str:
    pairs = {p["pair_id"]: p for p in pool["pairs"]}
    items = [
        {"id": pid, "cv": pairs[pid]["cv"], "job": str(pairs[pid]["job_id"])} for pid in pair_ids
    ]  # fmt: skip — KHÔNG đưa `sources` vào trang
    cvs = {c: pool["cvs"][c] for c in {i["cv"] for i in items}}
    jobs = {j: pool["jobs"][j] for j in {i["job"] for i in items}}
    data = json.dumps({"annotator": annotator, "items": items, "cvs": cvs, "jobs": jobs},
                      ensure_ascii=False).replace("</", "<\\/")  # fmt: skip
    page = TEMPLATE_FILE.read_text(encoding="utf-8")
    page = page.replace("__ANNOTATOR__", html.escape(annotator)).replace("__GUIDE__", guide)
    return page.replace("__DATA__", data)  # dữ liệu thay sau cùng: không bị thay nhầm lần nữa


def cmd_assign(args) -> int:
    pool = json.loads(POOL_JSON.read_text(encoding="utf-8"))
    plan = assign(pool["pairs"], args.annotators, args.overlap)
    guide = html.escape((ROOT / "docs/labeling/relevance_guide_v1.md").read_text(encoding="utf-8"))
    (OUT / "assignment.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    LABELS_DIR.mkdir(parents=True, exist_ok=True)
    for who, ids in plan.items():
        (OUT / f"label_{who}.html").write_text(render_html(who, pool, ids, guide), encoding="utf-8")
        print(f"  {who}: {len(ids)} cặp → {OUT / f'label_{who}.html'}")
    return 0


# ---- Lệnh merge ----------------------------------------------------------------------
def cmd_merge(args) -> int:
    pool = json.loads(POOL_JSON.read_text(encoding="utf-8"))
    rows = []
    for f in sorted(LABELS_DIR.glob("*.jsonl")):
        rows += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line]
    cv_of = {p["pair_id"]: p["cv"] for p in pool["pairs"]}
    res = merge_labels(rows, set(cv_of), cv_of)
    (OUT / "gold.json").write_text(json.dumps(res["gold"], indent=1), encoding="utf-8")
    (OUT / "disagree.json").write_text(json.dumps(res["disagree_2plus"], indent=1),
                                       encoding="utf-8")  # fmt: skip
    duo = ", ".join(f"{k}: {v['kappa_quadratic']} ({v['n']} cặp)"
                    for k, v in res["kappa_by_pair"].items()) or "–"  # fmt: skip
    lines = [
        "# EN-04: tiến độ gán nhãn CV–JD",
        "",
        f"Pool {pool['built']} · {len(pool['cvs'])} CV · {res['pairs_total']} cặp "
        f"(Top {pool['top']} BM25 ∪ vector ∪ hybrid, kho {pool['corpus_size']} tin)",
        "",
        "| Chỉ số | Giá trị |",
        "|---|---|",
        f"| Cặp đã có nhãn | {res['pairs_labeled']}/{res['pairs_total']} ({res['pct']}%,"
        " mục tiêu ≥ 50% trước review Sprint 5) |",
        f"| Theo người | {', '.join(f'{k} {v}' for k, v in res['per_annotator'].items()) or '–'} |",
        f"| Phân bố nhãn 0/1/2/3 | {' / '.join(str(v) for v in res['label_dist'].values())} |",
        f"| Cặp chấm chồng | {res['overlap_pairs']} · kappa {res['kappa']} · kappa bậc hai "
        f"{res['kappa_quadratic']} (mục tiêu ≥ 0,6) |",
        f"| Kappa bậc hai theo cặp người | {duo} |",
        f"| Cặp lệch ≥ 2 bậc (bàn lại) | {len(res['disagree_2plus'])} (disagree.json) |",
        f"| CV đã chấm đủ (tính được nDCG@10) | {len(res['cvs_complete'])}/{len(pool['cvs'])} |",
        f"| Chấm dưới 5 giây | {res['fast_labels']} |",
        f"| Dòng bị bỏ | {res['issues'] or 'không có'} |",
        "",
    ]
    proxy = sum(r.get("source") == "claude-proxy" for r in rows)
    if proxy:  # nhãn Claude chấm thay: ghi ngay đầu báo cáo, không để bị hiểu là người chấm
        lines[1:1] = ["", f"> **{proxy}/{len(rows)} dòng nhãn do Claude chấm thay người** "
                      "(`source: \"claude-proxy\"`). Kappa ở dưới là độ nhất quán giữa hai lượt "
                      "của cùng một mô hình, không phải kappa người–người; nDCG@10 chưa được "
                      "người kiểm. Kiểm bằng người: lệnh `check-pages` / `agree`, kết quả ở "
                      "`reports/en04_human_check.md`."]  # fmt: skip
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


def cmd_eval(args) -> int:
    """nDCG@10 sơ bộ của 3 nguồn trên các CV đã chấm đủ (gold.json từ lệnh merge)."""
    pool = json.loads(POOL_JSON.read_text(encoding="utf-8"))
    gold_file = OUT / "gold.json"
    if not gold_file.exists():
        print("chưa có gold.json: chạy lệnh merge trước")
        return 2
    gold = json.loads(gold_file.read_text(encoding="utf-8"))
    cv_of = {p["pair_id"]: p["cv"] for p in pool["pairs"]}
    cvs = _complete_cvs(set(gold), set(cv_of), cv_of)
    res = evaluate(pool["pairs"], gold, cvs)
    (OUT / "eval.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    names = {"bm25": "BM25 (K)", "vector": "Vector (E)", "hybrid": "Hybrid (H, ranker-v1.1)"}
    lines = [
        "",
        f"## nDCG@10 sơ bộ trên {len(cvs)}/{len(pool['cvs'])} CV đã chấm đủ",
        "",
        "| Nguồn | nDCG@10 | Tỷ lệ tin nhãn ≥ 2 trong Top 10 | Số CV |",
        "|---|---|---|---|",
    ]
    for m, v in res["summary"].items():
        lines.append(f"| {names[m]} | {v['ndcg_at_10']} | {v['good_share']} | {v['cvs']} |")
    lines += ["", "Thứ tự lý tưởng dựng từ mọi tin đã chấm của CV (pool gộp 3 nguồn, Top 10 mỗi "
              "nguồn). Số sơ bộ khi chưa chấm đủ 30 CV.", ""]  # fmt: skip
    with REPORT_MD.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\n".join(lines))
    return 0


# ---- Kiểm nhãn Claude bằng người (S5-D08, sau khi nhãn 620 cặp do Claude chấm thay) -----
def cmd_check_pages(args) -> int:
    """Trang trống nhãn: 62 cặp chấm chồng cho từng người chấm chồng + `AUDIT_N` cặp kiểm."""
    pool = json.loads(POOL_JSON.read_text(encoding="utf-8"))
    plan = json.loads((OUT / "assignment.json").read_text(encoding="utf-8"))
    guide = html.escape((ROOT / "docs/labeling/relevance_guide_v1.md").read_text(encoding="utf-8"))
    ov = overlap_ids(pool["pairs"], plan)
    audit = audit_sample(pool["pairs"], set(ov), args.n)
    pages = {f"{who}_chong": ov for who in args.overlap_people}
    pages[f"{args.auditor}_kiem"] = audit
    (OUT / "check_pairs.json").write_text(json.dumps(pages, indent=1), encoding="utf-8")
    HUMAN_DIR.mkdir(parents=True, exist_ok=True)
    for who, ids in pages.items():
        (OUT / f"label_{who}.html").write_text(render_html(who, pool, ids, guide), encoding="utf-8")
        print(f"  {who}: {len(ids)} cặp → {OUT / f'label_{who}.html'}")
    return 0


def cmd_agree(args) -> int:
    """Kappa người–người và người–Claude từ `labels_human/` → reports/en04_human_check.md."""
    proxy: dict[str, int] = {}
    for f in sorted(LABELS_DIR.glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(line) if line else {}
            if r.get("source") == "claude-proxy" and r.get("pass") == 1:
                proxy[r["pair_id"]] = int(r["label"])
    rows = []
    for f in sorted(HUMAN_DIR.glob("*.jsonl")):
        rows += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line]
    rows = [r for r in rows if r.get("source") != "claude-proxy"]  # chỉ nhãn người
    rows, dropped = drop_fast(rows)
    res = agreement(rows, proxy)

    def row(name: str, s: dict) -> str:
        return (f"| {name} | {s['n']} | {s['kappa']} | {s['kappa_quadratic']} | {s['exact']} | "
                f"{s['mean_diff']} | {len(s['disagree_2plus'])} |")  # fmt: skip

    head = ["| Cặp so | Số cặp | Kappa | Kappa bậc hai | Trùng nhãn | Lệch TB | Lệch ≥ 2 |",
            "|---|---|---|---|---|---|---|"]  # fmt: skip
    hc = [s["kappa_quadratic"] for s in res["human_claude"].values() if s["n"] >= MIN_CHECK_N]
    small = [k for k, s in {**res["human_human"], **res["human_claude"]}.items()
             if 0 < s["n"] < MIN_CHECK_N]  # fmt: skip
    verdict = (f"chưa đủ nhãn người (cần ≥ {MIN_CHECK_N} cặp mỗi người)" if not hc else
               "người–Claude đạt ≥ 0,6: có cơ sở dùng 620 nhãn Claude để tính nDCG@10"
               if min(k or 0 for k in hc) >= 0.6 else
               "người–Claude < 0,6: nDCG@10 trên nhãn Claude chỉ là số sơ bộ")  # fmt: skip
    hh_ok = [s for s in res["human_human"].values() if s["n"] >= MIN_CHECK_N]
    verdict += (". Kappa người–người: chưa đủ cặp chấm chồng hợp lệ (cần ≥ "
                f"{MIN_CHECK_N}), chưa kết luận được" if not hh_ok else
                ". Kappa người–người (bậc hai): " + ", ".join(
                    str(s["kappa_quadratic"]) for s in hh_ok))  # fmt: skip
    if small:
        verdict += f". Dưới {MIN_CHECK_N} cặp, không tính vào kết luận: {', '.join(small)}"
    lines = ["# EN-04: kiểm nhãn bằng người (S5-D08)", "",
             f"Nhãn người: {res['labels'] or 'chưa có'} · nhãn Claude (lượt 1): {len(proxy)} cặp",
             "", f"Bỏ nhãn chấm dưới {FAST_MS // 1000} giây (chưa kịp đọc): "
             f"{dropped or 'không có'}",
             "", "## Người – người (cặp chấm chồng)", "", *head,
             *(row(k, v) for k, v in res["human_human"].items()),
             "", "## Người – Claude", "", *head,
             *(row(f"{k} – Claude", v) for k, v in res["human_claude"].items()),
             "", "Lệch TB = nhãn người − nhãn Claude (âm: Claude chấm cao tay hơn).", "",
             f"**Kết luận:** {verdict}.", ""]  # fmt: skip
    HUMAN_REPORT.write_text("\n".join(lines), encoding="utf-8")
    (OUT / "human_check.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("\n".join(lines))
    return 0


TEMPLATE_FILE = ROOT / "scripts" / "label_pool_template.html"  # trang 1 file, không cần mạng


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--as-of", help="ngày tính tin còn hạn (YYYY-MM-DD)")
    b.add_argument("--dsn-env", default="MATCHER_DATABASE_URL",
                   help="biến chứa chuỗi kết nối chỉ đọc (mặc định role matcher_ro)")  # fmt: skip
    b.set_defaults(fn=cmd_build)
    a = sub.add_parser("assign")
    a.add_argument("--annotators", nargs="+", default=["duy", "tung", "thinh"])
    a.add_argument("--overlap", type=float, default=0.1)
    a.set_defaults(fn=cmd_assign)
    m = sub.add_parser("merge")
    m.set_defaults(fn=cmd_merge)
    e = sub.add_parser("eval")
    e.set_defaults(fn=cmd_eval)
    c = sub.add_parser("check-pages", help="trang trống nhãn để người kiểm nhãn Claude")
    c.add_argument("--overlap-people", nargs="+", default=["tung", "thinh"])
    c.add_argument("--auditor", default="duy")
    c.add_argument("--n", type=int, default=AUDIT_N)
    c.set_defaults(fn=cmd_check_pages)
    g = sub.add_parser("agree", help="kappa người–người, người–Claude từ labels_human/")
    g.set_defaults(fn=cmd_agree)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
