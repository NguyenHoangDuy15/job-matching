"""S7-D01 (US-30): đo "0 kỹ năng bịa trên 30 mẫu" cho giải thích có kiểm duyệt.

    uv run python scripts/eval_explain.py tables      # 30 cặp CV–JD → bảng bằng chứng (DB chỉ đọc)
    uv run python scripts/eval_explain.py run         # gọi Gemini + Guard, ghi kết quả (cache file)
    uv run python scripts/eval_explain.py control     # 90 câu bị sửa có chủ ý: Guard phải bắt 90/90
    uv run python scripts/eval_explain.py report      # reports/s7_d01_explain.md
    uv run python scripts/eval_explain.py hr-low      # S8: CV thật × tin điểm thấp / giữa (bản HR)
    uv run python scripts/eval_explain.py real-run --input hr_low

Mẫu: 30 cặp từ pool nhãn EN-04 (data/eval/label_pool/components.json, tin còn trong kho), chia đều
3 bậc điểm H (ranker hiện hành): 10 cao / 10 giữa / 10 thấp, xoay vòng theo CV để trải nhiều nhóm
nghề. Bảng bằng chứng dựng đúng như API: score_job → build_gap → build_table.
Kết quả chi tiết ở data/eval/explain/ (gitignored: có tên tin, hồ sơ CV thật); báo cáo chỉ có số
tổng hợp và ví dụ từ CV giả lập.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

OUT = ROOT / "data" / "eval" / "explain"
TABLES_JSON = OUT / "tables.json"
CACHE_JSON = OUT / "cache.json"
CONTROL_JSON = OUT / "control.json"
REPORT_MD = ROOT / "reports" / "s7_d01_explain.md"
COMPONENTS_JSON = ROOT / "data" / "eval" / "label_pool" / "components.json"
N_PER_TIER = 10
SEED = 701
CALL_INTERVAL_S = 4.0  # gói miễn phí: ≤ 15 lượt / phút
# Kỹ năng phổ biến dùng để chèn bịa trong mẫu đối chứng (chọn cái đầu tiên KHÔNG có trong bảng).
INJECT = ["docker", "python", "aws", "kubernetes", "react", "java", "sql", "git", "linux", "figma"]


# ---- chọn mẫu + dựng bảng -----------------------------------------------------------------
def pick_pairs(rows: list[dict], cfg) -> list[dict]:
    from eval.ranking_eval import hybrid_score

    rows = [dict(r, H2=hybrid_score(r, cfg)) for r in rows if r.get("in_corpus")]
    rows.sort(key=lambda r: r["H2"])
    n = len(rows)
    tiers = {"thấp": rows[: n // 3], "giữa": rows[n // 3 : 2 * n // 3], "cao": rows[2 * n // 3 :]}
    rnd = random.Random(SEED)
    out = []
    for name, tier in tiers.items():
        by_cv = defaultdict(list)
        for r in tier:
            by_cv[r["cv"]].append(r)
        cvs = sorted(by_cv)
        rnd.shuffle(cvs)
        for c in cvs:
            rnd.shuffle(by_cv[c])
        picked, i = [], 0
        while len(picked) < N_PER_TIER and any(by_cv.values()):
            c = cvs[i % len(cvs)]
            if by_cv[c]:
                picked.append({**by_cv[c].pop(), "tier": name})
            i += 1
        out += picked
    return out


def cmd_tables(args) -> int:
    import os

    from cvparser.pipeline import parse_cv
    from explain.evidence import build_table
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config, required_years
    from ranking.engine import MatcherDB
    from ranking.gap import build_gap
    from ranking.rank import cv_input_from_profile, job_skill_names, score_job
    from scripts.build_label_pool import _cv_files
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    load_env_file(("MATCHER_DATABASE_URL",))
    comp = json.loads(COMPONENTS_JSON.read_text(encoding="utf-8"))
    tax, cfg = load_taxonomy(SKILLS_YAML), load_ranker_config()
    pairs = pick_pairs(comp["rows"], cfg)
    db = MatcherDB(os.environ["MATCHER_DATABASE_URL"].replace("+psycopg", ""))  # chỉ đọc
    snap = db.build_snapshot()
    as_of = date.fromisoformat(comp["meta"]["pool_built"])
    files = dict(_cv_files())
    profiles: dict[str, dict] = {}
    out = []
    for p in pairs:
        code, jid = p["cv"], int(p["job_id"])
        if code not in profiles:
            parsed = parse_cv(files[code].read_bytes(), filename=files[code].name, as_of=as_of)
            prof = parsed["profile"]
            profiles[code] = {
                "target_title": prof["target_title"],
                "years_exp": prof["years_exp"],
                "sections": parsed["sections"],
                "skills": prof["skills"],
            }
        prof = profiles[code]
        cv_in = cv_input_from_profile(prof, None, None)
        job = snap.jobs.get(jid)
        if job is None:
            print(f"  bỏ {p['pair_id']}: tin không còn trong kho")
            continue
        scored = score_job(job, cv_in, p["K"], p["E"], tax, cfg)
        names = {**job_skill_names([job]), **cv_in.skill_names}
        gap = build_gap(
            scored.match if scored else None,
            jd_evidence=db.job_skill_evidence(jid),
            cv_skills=prof["skills"],
            cv_sections=prof["sections"],
            family_id=job.family_id,
            market=snap.market,
            tax=tax,
            names=names,
        )
        table = build_table(
            gap,
            job_title=job.title,
            score=scored.score if scored else None,
            cv_years=prof["years_exp"],
            required_years=required_years(job.years_exp_min, job.seniority, cfg),
        )
        out.append(
            {
                "pair_id": p["pair_id"],
                "cv": code,
                "source": comp["cvs"][code]["source"],
                "family": comp["cvs"][code]["family"],
                "tier": p["tier"],
                "job_id": jid,
                "table": _table_to_json(table),
            }
        )
    OUT.mkdir(parents=True, exist_ok=True)
    TABLES_JSON.write_text(
        json.dumps(
            {"built": date.today().isoformat(), "ranker": cfg.version, "pairs": out},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    rows = [len(o["table"]["rows"]) for o in out]
    print(
        f"→ {TABLES_JSON}: {len(out)} cặp, {len({o['cv'] for o in out})} CV, "
        f"kỹ năng/bảng trung vị {statistics.median(rows)} (min {min(rows)}, max {max(rows)})"
    )
    return 0


def _table_to_json(t) -> dict:
    from dataclasses import asdict

    return {**asdict(t), "rows": [asdict(r) for r in t.rows]}


def _table_from_json(d: dict):
    from explain.evidence import EvidenceTable, Row

    return EvidenceTable(**{**d, "rows": tuple(Row(**r) for r in d["rows"])})


# ---- chạy ---------------------------------------------------------------------------------
class FileStore:
    """Cache câu đạt trong file JSON (không ghi DB production); đếm lượt trúng cache / gọi."""

    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.rows: list[tuple] = []

    def get(self, key, model):
        return self.data.get(f"{key.hex()}:{model}")

    def put(self, key, model, items):
        self.data[f"{key.hex()}:{model}"] = items
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    def usage(self, model, tokens_in, tokens_out, cost, hit, latency_ms=None):
        self.rows.append((model, tokens_in, tokens_out, cost, hit))


def _version() -> str:
    from explain.explainer import load_explain_config

    return load_explain_config()["prompt_version"]


def results_path(version: str | None = None, audience: str = "seeker") -> Path:
    from explain.explainer import load_explain_config

    tail = "" if audience == "seeker" else f"-{audience}"
    return OUT / f"results_{version or load_explain_config()['prompt_version']}{tail}.json"


def _explainer(store):
    from explain.explainer import from_env
    from ingestion.crawl import load_env_file
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    load_env_file(("LLM_API_KEY",))
    tax = load_taxonomy(SKILLS_YAML)
    return from_env(tax, store=store), tax


def cmd_run(args) -> int:
    aud = args.audience
    data = json.loads(TABLES_JSON.read_text(encoding="utf-8"))
    store = FileStore(CACHE_JSON)
    ex, _ = _explainer(store)
    if ex.client is None:
        print("thiếu LLM_API_KEY: chỉ chạy được câu mẫu")
        return 2
    results, last = [], 0.0
    for i, p in enumerate(data["pairs"], 1):
        table = _table_from_json(p["table"])
        live = all(store.get(ex.key(table, aud), m) is None for m in ex.cfg["models"])
        if live:
            wait = last + CALL_INTERVAL_S - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        e = ex.explain(table, aud)
        if live:
            last = time.monotonic()
        final = ex.guard.check(
            {"fit": e.fit, "improve": e.improve, "mentions": e.mentions}, ex.prepare(table), aud
        )
        results.append(
            {
                "pair_id": p["pair_id"],
                "tier": p["tier"],
                "family": p["family"],
                "source": p["source"],
                "rows": len(table.rows),
                "rows_sent": len(ex.prepare(table).rows),
                "out": {"fit": e.fit, "improve": e.improve, "mentions": e.mentions},
                "via": e.source,
                "model": e.model,
                "ms": e.ms,
                "tokens": e.tokens,
                "attempts": e.attempts,
                "warnings": e.warnings,
                "final_violations": [str(v) for v in final.violations],
                "final_fabricated": [str(v) for v in final.fabricated],
                "detected": list(final.detected),
            }
        )
        fab_raw = sum(len(a.get("fabricated") or []) for a in e.attempts)
        print(
            f"  {i:2d}. {p['pair_id']:<10} {p['tier']:<4} {e.source:<8} {e.ms:5d} ms  "
            f"lượt {len(e.attempts)}  bịa thô {fab_raw}  bịa cuối {len(final.fabricated)}"
        )
    run_no = 1
    if results_path(audience=aud).exists():
        prev = json.loads(results_path(audience=aud).read_text(encoding="utf-8"))
        run_no = len(prev.get("runs", [])) + 1
        runs = prev.get("runs", [])
    else:
        runs = []
    usage = store.rows
    runs.append(
        {
            "run": run_no,
            "at": time.strftime("%Y-%m-%d %H:%M"),
            "results": results,
            "usage": {
                "calls": sum(not u[4] for u in usage),
                "hits": sum(u[4] for u in usage),
                "tokens_in": sum(u[1] for u in usage),
                "tokens_out": sum(u[2] for u in usage),
                "cost_usd": round(sum(u[3] for u in usage), 6),
            },
        }
    )
    results_path(audience=aud).write_text(
        json.dumps({"runs": runs}, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    fin = sum(len(r["final_fabricated"]) for r in results)
    print(f"→ lượt chạy {run_no}: {len(results)} mẫu · kỹ năng bịa sau kiểm tra: {fin}")
    return 0 if fin == 0 else 1


# ---- mẫu đối chứng ------------------------------------------------------------------------
def tamper(out: dict, table, tax) -> list[tuple[str, dict]]:
    """3 kiểu bịa cho một câu đạt: chèn kỹ năng ngoài bảng vào chữ · khai sai claim · nhắc kỹ năng
    CV chưa thể hiện như điểm hợp (nếu bảng không có nhóm thiếu: khai một skill_id ngoài bảng)."""
    allowed = table.ids() | table.via_ids()
    extra = next(s for s in INJECT if s not in allowed)
    name = tax.get(extra).name
    cases = [
        (
            "chèn kỹ năng ngoài bảng vào chữ",
            {**out, "fit": out["fit"].rstrip(". ") + f", kèm kinh nghiệm {name}."},
        )
    ]
    flip = {"has": "missing", "partial": "missing", "missing": "has"}
    if out.get("mentions"):
        m0 = out["mentions"][0]
        ms = [{**m0, "claim": flip[m0["claim"]]}] + out["mentions"][1:]
        cases.append(("khai sai claim", {**out, "mentions": ms}))
    else:
        cases.append(
            ("khai skill_id ngoài bảng", {**out, "mentions": [{"skill_id": extra, "claim": "has"}]})
        )
    miss = next(
        (r for r in table.rows if r.group == "missing" and r.id not in table.via_ids()), None
    )
    if miss:
        cases.append(
            (
                "nhắc kỹ năng thiếu như điểm hợp",
                {**out, "fit": f"CV thể hiện tốt {miss.name}. " + out["fit"]},
            )
        )
    else:
        cases.append(
            (
                "khai skill_id ngoài bảng",
                {
                    **out,
                    "mentions": list(out.get("mentions") or [])
                    + [{"skill_id": extra, "claim": "has"}],
                },
            )
        )
    return cases


def cmd_control(args) -> int:
    data = json.loads(TABLES_JSON.read_text(encoding="utf-8"))
    res = json.loads(results_path().read_text(encoding="utf-8"))["runs"][0]["results"]
    by_id = {r["pair_id"]: r for r in res}
    ex, tax = _explainer(FileStore(OUT / "_control_cache.json"))
    rows, caught = [], Counter()
    total = Counter()
    for p in data["pairs"]:
        table = ex.prepare(_table_from_json(p["table"]))
        base = by_id[p["pair_id"]]["out"]
        assert ex.guard.check(base, table).ok
        for kind, bad in tamper(base, table, tax):
            r = ex.guard.check(bad, table)
            total[kind] += 1
            caught[kind] += bool(r.fabricated)
            rows.append(
                {
                    "pair_id": p["pair_id"],
                    "kind": kind,
                    "caught": bool(r.fabricated),
                    "codes": sorted({v.code for v in r.fabricated}),
                }
            )
    CONTROL_JSON.write_text(
        json.dumps(
            {"total": dict(total), "caught": dict(caught), "rows": rows},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    for k in total:
        print(f"  {k:<36} bắt {caught[k]}/{total[k]}")
    print(f"→ tổng: bắt {sum(caught.values())}/{sum(total.values())}")
    return 0 if caught == total else 1


# ---- báo cáo ------------------------------------------------------------------------------
def _pct(a, b):
    return "—" if not b else f"{a / b * 100:.0f}%".replace(".", ",")


def _q(vals, q):
    if not vals:
        return 0
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(round(q * (len(vals) - 1))))]


def summarize(results: list[dict]) -> dict:
    first = [r["attempts"][0] for r in results if r["attempts"] and "raw" in r["attempts"][0]]
    raw_fab = Counter()
    for a in first:
        for v in a.get("fabricated") or []:
            raw_fab[v.split(":")[0]] += 1
    all_viol = Counter(
        v.split(":")[0] for r in results for a in r["attempts"] for v in a.get("violations") or []
    )
    live = [r["ms"] for r in results if r["via"] in ("llm", "template") and r["attempts"]]
    return {
        "n": len(results),
        "via": Counter(r["via"] for r in results),
        "first_ok": sum(a["status"] == "ok" for a in first),
        "first_n": len(first),
        "first_fab_samples": sum(bool(a.get("fabricated")) for a in first),
        "raw_fab": raw_fab,
        "all_viol": all_viol,
        "retry_ok": sum(1 for r in results if r["via"] == "llm" and len(r["attempts"]) > 1),
        "final_fab": sum(len(r["final_fabricated"]) for r in results),
        "final_viol": sum(len(r["final_violations"]) for r in results),
        "warn": Counter(w.split(":")[0] for r in results for w in r["warnings"]),
        "ms_p50": _q(live, 0.5),
        "ms_p95": _q(live, 0.95),
        "ms_max": max(live or [0]),
        "over_4s": sum(m > 4000 for m in live),
        "live_n": len(live),
        "mentions": statistics.mean(len(r["out"]["mentions"]) for r in results),
        "chars": statistics.mean(
            len(r["out"]["fit"]) + len(r["out"]["improve"]) + 1 for r in results
        ),
    }


def cmd_report(args) -> int:
    data = json.loads(TABLES_JSON.read_text(encoding="utf-8"))
    runs = json.loads(results_path().read_text(encoding="utf-8"))["runs"]
    ctrl = json.loads(CONTROL_JSON.read_text(encoding="utf-8"))
    notes_path = OUT / "manual_review.json"
    notes = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path.exists() else None
    s1 = summarize(runs[0]["results"])
    last = runs[-1]
    s2 = summarize(last["results"]) if len(runs) > 1 else None
    history = []
    files = [f for f in OUT.glob("results_explain-v*.json") if f.stem.split("-v")[1].isdigit()]
    for f in sorted(files, key=lambda f: int(f.stem.split("-v")[1])):
        h = summarize(json.loads(f.read_text(encoding="utf-8"))["runs"][0]["results"])
        history.append((f.stem.removeprefix("results_"), h))
    REPORT_MD.write_text(
        render(data, runs[0], s1, last if s2 else None, s2, ctrl, notes, history), encoding="utf-8"
    )
    print(f"→ {REPORT_MD}")
    return 0


def render(data, run1, s1, run2, s2, ctrl, notes, history=()) -> str:
    pairs = data["pairs"]
    fam = Counter(p["family"] for p in pairs)
    tiers = Counter(p["tier"] for p in pairs)
    rows = [len(p["table"]["rows"]) for p in pairs]
    groups = Counter(r["group"] for p in pairs for r in p["table"]["rows"])
    u1 = run1["usage"]
    L = [
        "# S7-D01 · Giải thích có kiểm duyệt: 0 kỹ năng bịa trên 30 mẫu",
        "",
        f"Đo {run1['at']} · ranker {data['ranker']} · model `gemini-3.5-flash-lite` · prompt "
        f"`{_version()}` · lệnh `scripts/eval_explain.py tables | run | control | report`.",
        "",
        "## Kết quả",
        "",
        "| Chỉ số | Giá trị |",
        "|---|---|",
        f"| **Kỹ năng bịa trong câu hiện cho người dùng (AC)** | **{s1['final_fab']} / "
        f"{s1['n']} mẫu** |",
        f"| Mẫu đối chứng bị sửa có chủ ý, Guard bắt được | {sum(ctrl['caught'].values())} / "
        f"{sum(ctrl['total'].values())} |",
        f"| LLM đạt ngay lượt đầu | {s1['first_ok']} / {s1['first_n']} |",
        f"| LLM lượt đầu có kỹ năng bịa (Guard chặn) | {s1['first_fab_samples']} / "
        f"{s1['first_n']} mẫu |",
        f"| Nguồn câu cuối: LLM / câu mẫu | {s1['via'].get('llm', 0)} / "
        f"{s1['via'].get('template', 0)} |",
        f"| Đạt sau lượt gọi lại | {s1['retry_ok']} |",
        f"| Thời gian lần đầu p50 / p95 / max | {s1['ms_p50']} / {s1['ms_p95']} / {s1['ms_max']} "
        f"ms (vượt 4 giây: {s1['over_4s']}) |",
        f"| Token vào / ra (lượt 1) | {u1['tokens_in']:,} / {u1['tokens_out']:,} |".replace(
            ",", "."
        ),
        f"| Chi phí ước tính nếu trả phí (lượt 1) | {u1['cost_usd']:.4f} USD |",
    ]
    if s2:
        u2 = run2["usage"]
        cache_ms = [r["ms"] for r in run2["results"] if r["via"] == "cache"]
        L.append(
            f"| Chạy lại lượt {run2['run']}: trúng cache | {s2['via'].get('cache', 0)} / "
            f"{s2['n']} (max {max(cache_ms or [0])} ms) · gọi mới {u2['calls']} (câu mẫu "
            "không vào cache nên lần sau gọi lại) |"
        )
    if history:
        L += [
            "",
            "## Các vòng chỉnh prompt (cùng 30 mẫu, Guard bản cuối không đổi luật bịa)",
            "",
            "| Prompt | Câu LLM / câu mẫu | Đạt ngay lượt đầu | Bịa ở lượt đầu (bị chặn) | "
            "Bịa trong câu hiện | p95 ms |",
            "|---|---|---|---|---|---|",
        ]
        for ver, h in history:
            L.append(
                f"| `{ver}` | {h['via'].get('llm', 0)} / {h['via'].get('template', 0)} | "
                f"{h['first_ok']} / {h['first_n']} | {h['first_fab_samples']} | "
                f"{h['final_fab']} | {h['ms_p95']} |"
            )
        if notes and notes.get("rounds"):
            L += [""] + [f"- `{k}`: {v}" for k, v in notes["rounds"].items()]
    L += [
        "",
        "## Mẫu",
        "",
        f"- {len(pairs)} cặp CV–JD từ pool nhãn EN-04, {len({p['cv'] for p in pairs})} CV, bậc "
        "điểm " + ", ".join(f"{k} {v}" for k, v in tiers.items()) + ".",
        "- Nhóm nghề CV: " + ", ".join(f"{k} {v}" for k, v in sorted(fam.items())) + ".",
        f"- Kỹ năng trong bảng: trung vị {statistics.median(rows)}, ít nhất {min(rows)}, "
        "nhiều nhất "
        f"{max(rows)}; tổng {sum(rows)} dòng: có bằng chứng {groups['strong']}, chưa rõ "
        f"{groups['weak']}, CV chưa thể hiện {groups['missing']}.",
        f"- Gửi LLM sau khi cắt (có bằng chứng ≤ 3, chưa rõ ≤ 2, thiếu ≤ 2): trung vị "
        f"{statistics.median(r['rows_sent'] for r in run1['results'])} kỹ năng / bảng.",
        "",
        "## Vi phạm LLM gây ra (mọi lượt gọi, trước khi hiện)",
        "",
        "| Mã | Số lần | Nghĩa |",
        "|---|---|---|",
    ]
    meaning = {
        "fabricated_skill": "nhắc kỹ năng ngoài bảng (bịa)",
        "missing_in_fit": "nói CV có kỹ năng mà CV chưa thể hiện (bịa)",
        "claim_mismatch": "khai claim sai nhóm (bịa)",
        "unknown_mention": "khai skill_id ngoài bảng (bịa)",
        "strong_in_improve": "khuyên bổ sung kỹ năng đã có bằng chứng",
        "banned_phrase": 'từ chỉ mức thành thạo / "không biết"',
        "number_not_in_table": "con số không có trong bảng",
        "too_long": "quá dài",
        "too_many_sentences": "quá 3 câu",
        "schema": "sai schema",
        "too_many_skills": "một phần nhắc quá 4 kỹ năng (khó đọc)",
        "level_mismatch": "gọi kỹ năng ưu tiên là bắt buộc hoặc ngược lại",
        "slug_in_text": "viết mã kỹ năng thay vì tên",
        "years_claim": "nói đủ / chưa đủ số năm sai với bảng",
    }
    for code, n in s1["all_viol"].most_common():
        L.append(f"| `{code}` | {n} | {meaning.get(code, '')} |")
    if not s1["all_viol"]:
        L.append("| — | 0 | |")
    L += [
        "",
        "## Mẫu đối chứng (Guard có bắt được bịa không)",
        "",
        "| Kiểu sửa | Bắt được |",
        "|---|---|",
    ]
    for k, n in ctrl["total"].items():
        L.append(f"| {k} | {ctrl['caught'].get(k, 0)} / {n} |")
    if notes:
        L += ["", "## Đọc tay 30 câu", ""] + [f"- {n}" for n in notes["notes"]]
    L += ["", "## Ví dụ (CV giả lập, không phải CV thật)", ""]
    shown = 0
    for r in run1["results"]:
        if r["source"] == "r" or shown >= 3:
            continue
        shown += 1
        L.append(
            f"- **{r['tier']} · {r['family']}** ({r['via']}): {r['out']['fit']} "
            f"*{r['out']['improve']}*"
        )
    L += [
        "",
        "## Giới hạn",
        "",
        "- Lớp dò trên chữ dựa vào từ điển 381 kỹ năng: kỹ năng ngoài từ điển chỉ bị CẢNH BÁO "
        "(`unknown_term`) để đọc tay, không tự chặn. Lượt này: "
        f"{s1['warn'].get('unknown_term', 0)} cảnh báo.",
        "- Guard kiểm kỹ năng và con số, không kiểm được câu chữ diễn giải sai (đọc tay bù).",
        "- Không gửi đoạn trích CV cho Gemini (gói miễn phí được dùng dữ liệu gửi lên): câu giải "
        "thích nói theo nhóm bằng chứng, đoạn trích CV hiện ở bảng kỹ năng cạnh bên.",
        "",
    ]
    return "\n".join(L)


# ---- S7-D06: 20 giải thích thật ------------------------------------------------------------
REAL_JSON = OUT / "real20.json"
REAL_SQL = """
select q.requester_id, q.id, r.rank, r.score_h, r.gap, c.years_exp, j.title, j.years_exp_min,
       j.seniority
  from app.match_results r
  join app.match_requests q on q.id = r.request_id
  join app.cvs c on c.id = q.cv_id
  join core.jobs j on j.id = r.job_id
 where q.kind = 'seeker_topn' and r.gap is not null
 order by q.created_at desc, r.rank
"""


def pick_real(rows: list, n: int = 14) -> list:
    """Chia đều theo tài khoản; trong mỗi tài khoản lấy trải đều theo điểm (thấp → cao) trên mọi
    lượt chấm, để có cả tin hợp kém (tập EN-04 chỉ có điểm 89–100)."""
    by_user: dict = defaultdict(list)
    for r in rows:
        by_user[r[0]].append(r)
    users = sorted(by_user, key=lambda u: -len(by_user[u]))
    share = {u: max(1, round(n * len(by_user[u]) / len(rows))) for u in users}
    while sum(share.values()) > n:
        share[max(share, key=share.get)] -= 1
    while sum(share.values()) < n:
        share[users[0]] += 1
    out = []
    for u in users:
        rs = sorted(by_user[u], key=lambda r: float(r[3]))  # theo điểm: có cả tin điểm thấp
        k = share[u]
        idx = sorted({round(i * (len(rs) - 1) / max(1, k - 1)) for i in range(k)})
        out += [rs[i] for i in idx]
    return out[:n]


def cmd_real(args) -> int:
    """Dựng 20 bảng thật: 14 kết quả Top N thật trên production (đọc, không ghi) + 6 bảng từ CV
    thật đã xin phép của EN-04 (bản cho nhà tuyển dụng). Tài khoản được ẩn danh u0..u3."""
    import os

    import psycopg

    from explain.evidence import table_from_stored
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config, required_years

    _, tax = _explainer(FileStore(OUT / "_tmp.json"))
    load_env_file(("DATABASE_URL",))
    with psycopg.connect(os.environ["DATABASE_URL"].replace("+psycopg", "")) as c:
        c.execute("set transaction read only")
        rows = c.execute(REAL_SQL).fetchall()
    cfg = load_ranker_config()
    anon = {u: f"u{i}" for i, u in enumerate(dict.fromkeys(r[0] for r in rows))}
    samples = []
    for r in pick_real(rows):
        user, req, rank_, score, gap, cv_years, title, ymin, sen = r
        t = table_from_stored(gap, job_title=title, score=float(score),
                              cv_years=None if cv_years is None else float(cv_years),
                              required_years=required_years(
                                  None if ymin is None else float(ymin), sen, cfg),
                              tax=tax)  # fmt: skip
        samples.append({"id": f"{anon[user]}-q{req % 1000}-r{rank_}", "audience": "seeker",
                        "nguon": "Top N thật (production)", "score": float(score),
                        "table": _table_to_json(t)})  # fmt: skip
    data = json.loads(TABLES_JSON.read_text(encoding="utf-8"))
    hr = [p for p in data["pairs"] if p["source"] == "r"][::2][:6]
    for p in hr:
        samples.append({"id": p["pair_id"], "audience": "hr", "nguon": "CV thật EN-04 (HR)",
                        "score": p["table"]["score"], "table": p["table"]})  # fmt: skip
    REAL_JSON.write_text(json.dumps({"built": date.today().isoformat(), "samples": samples},
                                    ensure_ascii=False, indent=1), encoding="utf-8")  # fmt: skip
    print(
        f"→ {REAL_JSON}: {len(samples)} mẫu · điểm "
        f"{min(s['score'] for s in samples)}–{max(s['score'] for s in samples)}"
    )
    return 0


HR_LOW_JSON = OUT / "hr_low.json"
HR_LOW_SEED = 803
# Bậc điểm H cho ca HR "chưa hợp": S7-D06 chỉ đọc ứng viên 95–100 vì cặp trong pool EN-04 đều là
# Top 10 của một hệ (H dồn về 95–100). HR thật tải cả lô CV cho một JD: sẽ gặp ứng viên lệch nghề.
HR_LOW_TIERS = {"thấp": (20.0, 45.0), "giữa": (45.0, 70.0)}


def cmd_hr_low(args) -> int:
    """S8: ghép CV thật đã xin phép (nguồn r) với tin trong kho ở bậc điểm thấp / giữa → bảng
    bằng chứng bản HR, dựng như API (score_job → build_gap → build_table). Chỉ đọc DB."""
    import os
    import random

    from cvparser.pipeline import parse_cv
    from embedding.chunker import cv_record_chunks
    from embedding.embedder import from_env
    from explain.evidence import build_table
    from ingestion.crawl import load_env_file
    from ingestion.job_family import infer_job_family, load_rules
    from ranking.components import load_ranker_config, required_years
    from ranking.engine import MatcherDB
    from ranking.gap import build_gap
    from ranking.rank import cv_input_from_profile, job_skill_names, score_job, signals
    from ranking.semantic import CvVectorCache
    from scripts.build_label_pool import _cv_files
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    load_env_file(("MATCHER_DATABASE_URL", "EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN"))
    tax, cfg = load_taxonomy(SKILLS_YAML), load_ranker_config()
    emb = from_env()
    cache = CvVectorCache(emb) if emb is not None else None
    db = MatcherDB(os.environ["MATCHER_DATABASE_URL"].replace("+psycopg", ""))  # chỉ đọc
    snap = db.build_snapshot()
    rules = load_rules()
    rnd = random.Random(HR_LOW_SEED)
    samples = []
    for code, path in _cv_files():
        if not code.startswith("r"):  # chỉ CV thật đã đồng ý cho dùng (docs/labeling/cv_real.md)
            continue
        parsed = parse_cv(path.read_bytes(), filename=path.name, as_of=date.today())
        if parsed["status"] != "parsed":
            continue
        prof = parsed["profile"]
        profile = {"target_title": prof["target_title"], "years_exp": prof["years_exp"],
                   "sections": parsed["sections"], "skills": prof["skills"]}  # fmt: skip
        vecs = None
        if cache is not None:
            chunks = cv_record_chunks(profile["sections"], profile["target_title"],
                                      profile["skills"])  # fmt: skip
            vecs = cache.vectors_for_texts([c.content for c in chunks]) if chunks else None
        cv_in = cv_input_from_profile(profile, vecs, getattr(cache, "model", None))
        strong = [x["skill_id"] for x in prof["skills"] if x["evidence_level"] == "strong"]
        cv_family, _ = infer_job_family(prof["target_title"], strong, rules)
        kw, sem = signals(snap, cv_in)
        scored = []
        for jid, job in snap.jobs.items():
            if sum(lvl == "required" for _, _, lvl in job.skills) < 3:
                continue  # JD ít kỹ năng: bảng bằng chứng gần rỗng, không đáng đọc
            k = kw.k_of(jid) if kw is not None else None
            e = sem.e_of(jid) if sem is not None else None
            hit = score_job(job, cv_in, k, e, tax, cfg)
            if hit is not None:
                scored.append(hit)
        for tier, (lo, hi) in HR_LOW_TIERS.items():
            pool = [h for h in scored if lo <= h.score < hi]
            if tier == "thấp":  # ưu tiên tin khác nghề: ca HR hay gặp nhất khi tải cả lô CV
                pool = [h for h in pool if h.job.family_id != cv_family] or pool
            if not pool:
                print(f"  {code}: không có tin ở bậc {tier}")
                continue
            pool.sort(key=lambda h: h.job.id)
            hit = rnd.choice(pool)
            job = hit.job
            names = {**job_skill_names([job]), **cv_in.skill_names}
            gap = build_gap(hit.match, jd_evidence=db.job_skill_evidence(job.id),
                            cv_skills=prof["skills"], cv_sections=parsed["sections"],
                            family_id=job.family_id, market=snap.market, tax=tax,
                            names=names)  # fmt: skip
            table = build_table(gap, job_title=job.title, score=hit.score,
                                cv_years=prof["years_exp"],
                                required_years=required_years(job.years_exp_min, job.seniority,
                                                              cfg))  # fmt: skip
            samples.append({"id": f"{code}-{job.id}", "audience": "hr", "tier": tier,
                            "nguon": "CV thật EN-04 × tin lệch (HR)", "score": hit.score,
                            "same_family": job.family_id == cv_family,
                            "table": _table_to_json(table)})  # fmt: skip
            print(f"  {code} {tier:<4} H {hit.score:5.1f} · #{job.id} {job.title[:50]}")
    HR_LOW_JSON.write_text(json.dumps({"built": date.today().isoformat(), "ranker": cfg.version,
                                       "samples": samples}, ensure_ascii=False, indent=1),
                           encoding="utf-8")  # fmt: skip
    print(f"→ {HR_LOW_JSON}: {len(samples)} mẫu")
    return 0


def cmd_real_run(args) -> int:
    """Viết giải thích cho mẫu thật bằng prompt hiện tại → <input>_<prompt_version>.json
    (`--input real20`: 20 mẫu S7-D06; `--input hr_low`: ca HR điểm thấp / giữa, S8)."""
    name = getattr(args, "input", "real20")
    data = json.loads((REAL_JSON if name == "real20" else HR_LOW_JSON).read_text(encoding="utf-8"))
    store = FileStore(CACHE_JSON)
    ex, _ = _explainer(store)
    if ex.client is None:
        print("thiếu LLM_API_KEY")
        return 2
    out, last = [], 0.0
    for s in data["samples"]:
        table = _table_from_json(s["table"])
        if all(store.get(ex.key(table, s["audience"]), m) is None for m in ex.cfg["models"]):
            wait = last + CALL_INTERVAL_S - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            last = time.monotonic()
        e = ex.explain(table, s["audience"])
        out.append({"id": s["id"], "audience": s["audience"], "nguon": s["nguon"],
                    "score": s["score"], "rows": len(ex.prepare(table).rows), "source": e.source,
                    "reason": e.reason, "ms": e.ms, "fit": e.fit, "improve": e.improve,
                    "attempts": [{k: a.get(k) for k in ("status", "violations", "error")}
                                 for a in e.attempts]})  # fmt: skip
        print(
            f"{s['id']:<12} {s['audience']:<6} {e.source:<8} {e.ms:5d} ms | {e.fit} || {e.improve}"
        )
    f = OUT / f"{name}_{ex.cfg['prompt_version']}.json"
    f.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (
        ("tables", cmd_tables),
        ("run", cmd_run),
        ("control", cmd_control),
        ("report", cmd_report),
        ("real", cmd_real),
        ("real-run", cmd_real_run),
        ("hr-low", cmd_hr_low),
    ):
        sp = sub.add_parser(name)
        sp.set_defaults(fn=fn)
        if name == "run":
            sp.add_argument("--audience", choices=("seeker", "hr"), default="seeker")
        if name == "real-run":
            sp.add_argument("--input", choices=("real20", "hr_low"), default="real20")
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
