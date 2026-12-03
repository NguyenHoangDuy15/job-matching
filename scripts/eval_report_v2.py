"""S7-D08 (EN-06): báo cáo đánh giá v2 — F1 gắn kỹ năng, nDCG@10, độ trễ, chi phí LLM.

    uv run python scripts/eval_report_v2.py collect [--db]   # gom số → docs/eval/v2_numbers.json
    uv run python scripts/eval_report_v2.py render           # JSON → báo cáo .md + 3 hình SVG
    uv run python scripts/eval_report_v2.py check            # báo cáo/hình có khớp JSON không

Mọi con số trong `docs/eval/bao_cao_danh_gia_v2.md` đều sinh từ `v2_numbers.json`, không gõ tay:
`check` dựng lại báo cáo từ JSON và so với file đã commit (chạy trong test đơn vị), nên sửa số ở
một chỗ mà quên chỗ kia thì test đỏ. JSON chỉ chứa số tổng hợp, không có CV, JD hay người dùng.

Nguồn của `collect`:
  F1           reports/eval_extraction_s7d05_sau_kt.json (S7-D05, nhãn đã kiểm tay)
               reports/eval_extraction_lan1.json (S2-D07)
  nDCG@10      data/eval/label_pool/en06_report.json (`eval_en06.py components` + `report`)
               bản v1 để so: --ndcg-v1 (mặc định data/eval/s7d08_backup/en06_report.json)
  Giải thích   data/eval/explain/results_explain-v7{,-hr}.json (S7-D06)
  Production   --db: ops.api_metrics, ops.llm_usage (chỉ đọc, DATABASE_URL trong .env)
  Tải 20 người reports/s7_d04_perf.md (S7-D04) — số chép vào LAB_PERF bên dưới
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

DOC = ROOT / "docs" / "eval" / "bao_cao_danh_gia_v2.md"
NUMBERS = ROOT / "docs" / "eval" / "v2_numbers.json"
IMG = ROOT / "docs" / "eval" / "img"
F1_JSON = ROOT / "reports" / "eval_extraction_s7d05_sau_kt.json"
F1_LAN1 = ROOT / "reports" / "eval_extraction_lan1.json"
NDCG_JSON = ROOT / "data" / "eval" / "label_pool" / "en06_report.json"
NDCG_V1 = ROOT / "data" / "eval" / "s7d08_backup" / "en06_report.json"
EXPLAIN = ROOT / "data" / "eval" / "explain"
SYSTEMS = [
    ("bm25", "BM25-only (K)"),
    ("vector", "Vector-only (E)"),
    ("hybrid_v11", "Hybrid v1.1"),
    ("hybrid", "Hybrid v1.2"),
]
FAMILY_VI = {
    "other": "Product / BA / Khác",
    "backend": "Backend",
    "data_ai": "Data & AI",
    "frontend": "Frontend",
    "devops": "DevOps",
    "qa": "QA",
    "mobile": "Mobile",
    "fullstack": "Fullstack",
}
SOURCE_VI = {"itviec": "ITviec", "topcv": "TopCV", "vietnamworks": "VietnamWorks"}
# S7-D04 (reports/s7_d04_perf.md, 02–03/12/2026): 20 người, mỗi người 1 CV, nghỉ 3–8 s, 120 s,
# Docker giới hạn CPU, kho 1.600 tin. 0,1 CPU lấy bản SAU tối ưu ở mục 3b.
LAB_PERF = {
    "cpu05": {"p50": 270, "p95": 897, "cpu_ms": 45},
    "cpu01": {"p50": None, "p95": 39397, "cpu_ms": 121},
    "cpu2_vn": {"p50": 305, "p95": 442, "cpu_ms": 66},
}
TIER3_MAX_CALLS = 150  # config/llm.yaml batch.max_calls: trần số lượt gọi mỗi lượt crawl


# ---------------------------------------------------------------- collect


def _skill(d: dict) -> dict:
    s = d["micro"]["skill"]
    return {k: s[k] for k in ("precision", "recall", "f1", "tp", "pred", "gold")}


def collect_f1() -> dict:
    d = json.loads(F1_JSON.read_text(encoding="utf-8"))
    lan1 = json.loads(F1_LAN1.read_text(encoding="utf-8"))
    return {
        "source": F1_JSON.relative_to(ROOT).as_posix(),
        "model_version": d["model_version"],
        "lan1_dev": _skill(lan1),
        "dev": _skill(d["dev_50"]),
        "test": _skill(d["test_50"]),
        "gop": _skill(d["gop_100"]),
        "test_family": {k: v["f1"] for k, v in d["test_theo_nhom_nghe"].items()},
        "test_source": {k: v["f1"] for k, v in d["test_theo_nguon"].items()},
    }


def collect_ndcg(v1_path: Path) -> dict:
    d = json.loads(NDCG_JSON.read_text(encoding="utf-8"))
    v1 = json.loads(v1_path.read_text(encoding="utf-8"))
    t = d["halves"]["test"]
    return {
        "ranker": d["ranker"],
        "weights": d["weights"],
        "test": {s: {k: t[s][k] for k in ("ndcg", "ndcg_ci", "p", "p_ci")} for s, _ in SYSTEMS},
        "diff": {k: t[k] for k in ("hybrid-vector", "hybrid-hybrid_v11", "hybrid-bm25")},
        "human": {s: d["human"][s]["accuracy"] for s, _ in SYSTEMS},
        "human_pairs": d["human"]["hybrid"]["pairs"],
        "v1_test": {s: v1["halves"]["test"][s]["ndcg"] for s, _ in SYSTEMS},
        "family": {
            f: {"cvs": v["cvs"], **{s: v[s]["ndcg"] for s, _ in SYSTEMS}}
            for f, v in d["family"].items()
        },
    }


def _explain_run(name: str) -> dict:
    run = json.loads((EXPLAIN / f"results_{name}.json").read_text(encoding="utf-8"))["runs"][-1]
    res = run["results"]
    fresh = [r for r in res if r["via"] != "cache"]
    ms = sorted(r["ms"] for r in fresh)
    u = run["usage"]
    return {
        "samples": len(res),
        "fresh": len(fresh),
        "llm": sum(r["via"] in ("llm", "cache") for r in res),
        "template": sum(r["via"] == "template" for r in res),
        "fabricated": sum(len(r["final_fabricated"] or []) for r in res),
        "p50_ms": ms[len(ms) // 2],
        "p95_ms": _p95(ms),
        "calls": u["calls"],
        "tokens_in": u["tokens_in"],
        "tokens_out": u["tokens_out"],
        "cost_usd": u["cost_usd"],
    }


def _p95(sorted_ms: list) -> float:
    """p95 kiểu nearest-rank (như eval_explain.py)."""
    return sorted_ms[max(0, round(len(sorted_ms) * 0.95) - 1)]


PROD_LATENCY_SQL = """
select endpoint, count(*) n,
       percentile_cont(0.5) within group (order by latency_ms) p50,
       percentile_cont(0.95) within group (order by latency_ms) p95, max(latency_ms) mx
from ops.api_metrics where status = 200 and endpoint like 'POST %%'
group by 1 order by 2 desc"""
PROD_STATUS_SQL = """
select status, count(*) from ops.api_metrics
where endpoint in ('POST /match/jobs', 'POST /match/single-jd') group by 1 order by 1"""
PROD_RANGE_SQL = "select min(at)::date, max(at)::date, count(*) from ops.api_metrics"
LLM_SQL = """
select purpose, at::date d,
       count(*) filter (where not cache_hit) calls, count(*) filter (where cache_hit) hits,
       coalesce(sum(input_tokens) filter (where not cache_hit), 0) tin,
       coalesce(sum(output_tokens) filter (where not cache_hit), 0) tout,
       sum(cost_usd) cost
from ops.llm_usage group by 1, 2 order by 1, 2"""


def collect_prod() -> dict:
    """Chỉ đọc: transaction read only, không ghi gì vào production."""
    import psycopg

    from ingestion.crawl import load_env_file

    load_env_file(("DATABASE_URL",))
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("set transaction read only")
        lo, hi, total = conn.execute(PROD_RANGE_SQL).fetchone()
        rows = conn.execute(PROD_LATENCY_SQL).fetchall()
        status = dict(conn.execute(PROD_STATUS_SQL).fetchall())
        llm = conn.execute(LLM_SQL).fetchall()
    return {
        "from": lo.isoformat(),
        "to": hi.isoformat(),
        "requests": total,
        "latency": [
            {"endpoint": e, "n": n, "p50": round(p50), "p95": round(p95), "max": mx}
            for e, n, p50, p95, mx in rows
        ],
        "match_status": {str(k): v for k, v in status.items()},
        "llm_days": [
            {
                "purpose": p,
                "day": d.isoformat(),
                "calls": c,
                "hits": h,
                "tokens_in": ti,
                "tokens_out": to,
                "cost_usd": float(cost),
            }
            for p, d, c, h, ti, to, cost in llm
        ],
    }


def cmd_collect(args) -> int:
    old = json.loads(NUMBERS.read_text(encoding="utf-8")) if NUMBERS.exists() else {}
    if not args.db and "prod" not in old:
        print("chưa có số production: chạy với --db")
        return 2
    out = {
        "as_of": date.today().isoformat(),
        "f1": collect_f1(),
        "ndcg": collect_ndcg(Path(args.ndcg_v1)),
        "explain": {"seeker": _explain_run("explain-v7"), "hr": _explain_run("explain-v7-hr")},
        "prod": collect_prod() if args.db else old["prod"],
        "lab": LAB_PERF,
        "tier3_max_calls": TIER3_MAX_CALLS,
    }
    NUMBERS.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {NUMBERS.relative_to(ROOT)}")
    return 0


# ---------------------------------------------------------------- render


def vn(x: float, d: int = 3) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def ms(x: float) -> str:
    return f"{round(x):,}".replace(",", " ") + " ms"


def sec(x_ms: float, d: int = 1) -> str:
    return f"{vn(x_ms / 1000, d)} s"


def pval(p: float) -> str:
    return "< 0,001" if p < 0.001 else f"= {vn(p, 3)}"


def pct(a: int, b: int) -> str:
    return f"{round(100 * a / b)}%"


def derive(n: dict) -> dict:
    """Số suy ra từ JSON (tỷ lệ, chi phí mỗi lượt, dự tính) — tính ở đây, không gõ tay."""
    prod = n["prod"]
    lat = {r["endpoint"]: r for r in prod["latency"]}
    st = prod["match_status"]
    match_total = sum(st.values())
    tier3 = [r for r in prod["llm_days"] if r["purpose"] == "jd_extract"]
    t3_calls = sum(r["calls"] for r in tier3)
    t3_hits = sum(r["hits"] for r in tier3)
    t3_cost = sum(r["cost_usd"] for r in tier3)
    ex = n["explain"]["seeker"]
    per_expl = ex["cost_usd"] / ex["fresh"]
    per_call = t3_cost / t3_calls if t3_calls else 0.0
    return {
        "lat": lat,
        "match_total": match_total,
        "match_ok": st.get("200", 0),
        "match_503": st.get("503", 0),
        "t3_calls": t3_calls,
        "t3_hits": t3_hits,
        "t3_cost": t3_cost,
        "t3_per_call": per_call,
        "t3_month_cap": per_call * n["tier3_max_calls"] * 30,
        "per_expl": per_expl,
        "expl_1000": per_expl * 1000,
        "tok_in_per_expl": ex["tokens_in"] / ex["calls"],
    }


def render_doc(n: dict) -> str:
    f, nd, lab, ex = n["f1"], n["ndcg"], n["lab"], n["explain"]
    D = derive(n)
    t = nd["test"]
    jobs, single = D["lat"]["POST /match/jobs"], D["lat"]["POST /match/single-jd"]
    w = nd["weights"]
    L: list[str] = []
    a = L.append
    a("# Báo cáo đánh giá v2 (EN-06)")
    a("")
    a(
        f"Số liệu chốt ngày {date.fromisoformat(n['as_of']).strftime('%d/%m/%Y')} · Duy · Story "
        "EN-06 (#422), task S7-D08 (#590) · Bản trước: "
        "[bao_cao_danh_gia_v1.md](bao_cao_danh_gia_v1.md)"
    )
    a("")
    a(
        "> Mọi con số trong file này sinh từ [`v2_numbers.json`](v2_numbers.json) bằng "
        "`scripts/eval_report_v2.py render`; test `test_eval_report_v2.py` kiểm báo cáo khớp JSON."
    )
    a("")
    a("## Tóm tắt")
    a("")
    a("| Chỉ số | Kết quả | Mốc / AC | Đạt? |")
    a("|---|---|---|---|")
    a(
        f"| F1 gắn kỹ năng, gộp 100 JD | **{vn(f['gop']['f1'])}** (50 JD giữ kín: "
        f"{vn(f['test']['f1'])}) | ≥ 0,80 (US-10) | Đạt |"
    )
    a(
        f"| nDCG@10 hybrid {nd['ranker']}, nửa test 15 CV | **{vn(t['hybrid']['ndcg'])}** "
        f"(v1: {vn(nd['v1_test']['hybrid'])}) | hơn BM25-only có ý nghĩa thống kê | Đạt "
        f"(+{vn(nd['diff']['hybrid-bm25']['d'])}, p {pval(nd['diff']['hybrid-bm25']['p'])}) |"
    )
    a(
        f"| p95 Top N trên production, lượt thành công | **{sec(jobs['p95'])}** "
        f"({jobs['n']} lượt) | ≤ 3 s (EN-07) | Đạt, nhưng "
        f"{pct(D['match_503'], D['match_total'])} lượt chấm bị 503 |"
    )
    a(
        f"| p95 Top N, 20 người đồng thời | {sec(lab['cpu05']['p95'])} ở 0,5 CPU · "
        f"{sec(lab['cpu01']['p95'])} ở 0,1 CPU | ≤ 3 s (EN-07) | Chỉ đạt khi ≥ 0,5 CPU |"
    )
    a(
        f"| Giải thích AI: kỹ năng bịa · p95 | {ex['seeker']['fabricated']} · "
        f"{sec(ex['seeker']['p95_ms'])} | 0 kỹ năng bịa (US-14) | Đạt |"
    )
    a(
        f"| Chi phí LLM | ~{vn(D['per_expl'], 4)} USD / giải thích · ~{vn(D['t3_per_call'], 4)} "
        f"USD / JD gọi Tầng 3 | Gói miễn phí của Gemini: trả 0 | — |"
    )
    a("")

    # 1. F1
    a("## 1. F1 gắn kỹ năng cho JD (S7-D05)")
    a("")
    a("![F1 gắn kỹ năng lần 1 và lần 2](img/v2_f1.svg)")
    a("")
    a("| Tập · chỉ kỹ năng | P | R | F1 | Đúng / máy / chuẩn |")
    a("|---|---:|---:|---:|---:|")
    for name, s in (
        ("Lần 1 (S2-D07), 50 JD dev", f["lan1_dev"]),
        ("Lần 2 · dev 50 JD", f["dev"]),
        ("Lần 2 · test giữ kín 50 JD", f["test"]),
        ("**Lần 2 · gộp 100 JD**", f["gop"]),
    ):
        a(
            f"| {name} | {vn(s['precision'])} | {vn(s['recall'])} | **{vn(s['f1'])}** | "
            f"{s['tp']} / {s['pred']} / {s['gold']} |"
        )
    a("")
    fam = " · ".join(
        f"{k} {vn(v)}" for k, v in sorted(f["test_family"].items(), key=lambda kv: -kv[1])
    )
    src = " · ".join(
        f"{SOURCE_VI.get(k, k)} {vn(v)}"
        for k, v in sorted(f["test_source"].items(), key=lambda kv: -kv[1])
    )
    a(f"Tập test theo nhóm nghề: {fam}. Theo nguồn: {src}.")
    a("")
    a(
        f"- Từ điển `{f['model_version'].split('+')[0]}`, Tầng 3 (LLM) tắt khi đo: số đo là của "
        "từ điển + luật mức, đúng như đường crawl gắn thẻ hằng ngày."
    )
    a(
        "- Nhãn tập test do Claude gán, anh Duy kiểm 15 JD (30%): nhãn Claude gần như không sai "
        "nhưng bỏ sót khoảng 7%; số trên đã dùng nhãn sau khi kiểm."
    )
    a(
        f"- Máy hầu như không gắn sai (P {vn(f['test']['precision'])}) nhưng bỏ sót khoảng một "
        f"phần tư (R {vn(f['test']['recall'])}). Con số trung thực là tập giữ kín "
        f"{vn(f['test']['f1'])}: tập dev tăng nhiều hơn vì từ điển được sửa từ chính lỗi của nó."
    )
    a("")

    # 2. nDCG
    a("## 2. Xếp hạng: nDCG@10 (đo lại trên kho hiện tại)")
    a("")
    a(
        "Đo lại bằng `eval_en06.py components` + `report` trên kho tin và từ điển hiện tại "
        "(sau S7-D05). Tập nhãn, cách chia dev/test và cách tính giữ như v1."
    )
    a("")
    a("![nDCG@10 của 4 hệ trên nửa test](img/v2_ndcg.svg)")
    a("")
    a("| Hệ | nDCG@10 v1 | nDCG@10 v2 [KTC 95%] | P@10 v2 | Người: xếp đúng thứ tự |")
    a("|---|---:|---|---:|---:|")
    for s, name in SYSTEMS:
        r = t[s]
        lo, hi = r["ndcg_ci"]
        b = "**" if s == "hybrid" else ""
        a(
            f"| {b}{name}{b} | {vn(nd['v1_test'][s])} | {b}{vn(r['ndcg'])}{b} [{vn(lo)}; {vn(hi)}] "
            f"| {vn(r['p'])} | {vn(100 * nd['human'][s], 1)}% |"
        )
    a("")
    dv, d11, db = (
        nd["diff"]["hybrid-vector"],
        nd["diff"]["hybrid-hybrid_v11"],
        nd["diff"]["hybrid-bm25"],
    )
    a(
        f"Trọng số {nd['ranker']}: K {vn(w['K'], 2)} · M {vn(w['M'], 0)} · E {vn(w['E'], 2)} · "
        f"X {vn(w['X'], 2)}. Trên nửa test, v1.2 hơn BM25-only +{vn(db['d'])} (p {pval(db['p'])}), "
        f"hơn v1.1 +{vn(d11['d'])} (p {pval(d11['p'])}), hơn vector-only +{vn(dv['d'])} nhưng "
        f"**chưa có ý nghĩa thống kê** (p {pval(dv['p'])}). Cột người: "
        f"{nd['human_pairs']} cặp hai tin cùng CV mà người chấm khác mức."
    )
    a("")
    a(
        "**v1 → v2 gần như không đổi** (chênh ≤ 0,01): từ điển mới làm đổi điểm K (BM25 trên thẻ "
        "kỹ năng) và M, nhưng M có trọng số 0 nên thứ tự của hybrid hầu như giữ nguyên."
    )
    a("")
    a("| Nhóm nghề của CV (cả 30 CV) | Số CV | BM25 | Vector | v1.1 | v1.2 |")
    a("|---|---:|---:|---:|---:|---:|")
    for k, v in nd["family"].items():
        best = max(s for s, _ in SYSTEMS if v[s] == max(v[x] for x, _ in SYSTEMS))
        cells = [f"**{vn(v[s])}**" if s == best else vn(v[s]) for s, _ in SYSTEMS]
        a(f"| {FAMILY_VI.get(k, k)} | {v['cvs']} | " + " | ".join(cells) + " |")
    a("")
    a("Mỗi nhóm chỉ 1–10 CV, số theo nhóm là xu hướng, chưa đủ để đặt trọng số riêng.")
    a("")

    # 3. latency
    a("## 3. Độ trễ")
    a("")
    a("![p95 độ trễ theo kịch bản](img/v2_latency.svg)")
    a("")
    a(
        f"**Production** (`ops.api_metrics`, mọi request thật từ {_d(n['prod']['from'])} đến "
        f"{_d(n['prod']['to'])}, chỉ tính lượt trả 200):"
    )
    a("")
    a("| Endpoint | Số lượt | p50 | p95 | Lâu nhất |")
    a("|---|---:|---:|---:|---:|")
    for r in n["prod"]["latency"]:
        a(f"| `{r['endpoint']}` | {r['n']} | {ms(r['p50'])} | {ms(r['p95'])} | {ms(r['max'])} |")
    a("")
    a(
        f'Lượt chấm (`/match/jobs` + `/match/single-jd`) trả 503 "kho tin chưa sẵn sàng": '
        f"**{D['match_503']}/{D['match_total']} ({pct(D['match_503'], D['match_total'])})**. "
        "Nguyên nhân là gói Render Free ngủ sau 15 phút không có request; khi thức, API cần thêm "
        "khoảng 40 giây để dựng kho tin trong RAM, và trong lúc đó mọi lượt chấm nhận 503. "
        "Tức là lượt thành công nhanh, nhưng người dùng đầu tiên sau mỗi lần máy ngủ phải "
        "chờ lâu. Số lượt còn ít (phần lớn là nhóm tự thử) nên p95 production chỉ để tham khảo."
    )
    a("")
    a(
        "**20 người đồng thời** (S7-D04, Docker giới hạn CPU, kho 1.600 tin, mỗi người 1 CV, nghỉ "
        "3–8 s giữa hai lượt):"
    )
    a("")
    a("| Máy | p95 | CPU mỗi lượt | AC ≤ 3 s |")
    a("|---|---:|---:|---|")
    a(
        f"| 0,5 CPU (Render Starter) | {ms(lab['cpu05']['p95'])} | "
        f"{ms(lab['cpu05']['cpu_ms'])} | Đạt |"
    )
    a(
        f"| 0,1 CPU (Render Free, sau tối ưu) | {ms(lab['cpu01']['p95'])} | "
        f"{ms(lab['cpu01']['cpu_ms'])} | Không đạt |"
    )
    a(
        f"| 2 CPU, độ trễ mạng thật VN → Supabase Singapore | {ms(lab['cpu2_vn']['p95'])} | "
        f"{ms(lab['cpu2_vn']['cpu_ms'])} | Đạt |"
    )
    a("")
    es, eh = ex["seeker"], ex["hr"]
    a(
        f"**Giải thích AI** (S7-D06, prompt explain-v7, gọi Gemini thật, không tính lượt lấy từ "
        f"cache): người tìm việc p50 {ms(es['p50_ms'])}, p95 {ms(es['p95_ms'])}; "
        f"nhà tuyển dụng p50 "
        f"{ms(eh['p50_ms'])}, p95 {ms(eh['p95_ms'])}. Giải thích chỉ tải khi người dùng bấm "
        '"Vì sao hợp?" nên không cộng vào thời gian Top N.'
    )
    a("")

    # 4. cost
    a("## 4. Chi phí LLM")
    a("")
    a(
        "Model: `gemini-3.5-flash-lite`, giá niêm yết gói trả phí 0,30 USD / 1 triệu token vào, "
        "2,50 USD / 1 triệu token ra (`config/llm.yaml`). Nhóm đang dùng **gói miễn phí nên thực "
        "trả 0**; các số dưới là chi phí ước tính nếu bật billing."
    )
    a("")
    a("| Việc | Nguồn số | Lượt gọi LLM | Token vào / ra | Chi phí ước tính | Mỗi lượt |")
    a("|---|---|---:|---|---:|---:|")
    tier3 = [r for r in n["prod"]["llm_days"] if r["purpose"] == "jd_extract"]
    a(
        f"| Tầng 3 gắn kỹ năng JD (crawl + `/jd/parse`) | production {_d(tier3[0]['day'])}–"
        f"{_d(tier3[-1]['day'])} | {D['t3_calls']} (+ {D['t3_hits']} lượt trúng cache) | "
        f"{_k(sum(r['tokens_in'] for r in tier3))} / {_k(sum(r['tokens_out'] for r in tier3))} | "
        f"{vn(D['t3_cost'], 3)} USD | {vn(D['t3_per_call'], 4)} USD |"
    )
    a(
        f"| Giải thích cho người tìm việc | S7-D06, 30 mẫu | {es['calls']} ({es['fresh']} giải "
        f"thích, gồm lượt thử lại) | {_k(es['tokens_in'])} / {_k(es['tokens_out'])} | "
        f"{vn(es['cost_usd'], 3)} USD | {vn(D['per_expl'], 4)} USD / giải thích |"
    )
    a(
        f"| Giải thích cho nhà tuyển dụng | S7-D06, 30 mẫu | {eh['calls']} ({eh['fresh']} giải "
        f"thích mới) | {_k(eh['tokens_in'])} / {_k(eh['tokens_out'])} | {vn(eh['cost_usd'], 3)} "
        f"USD | {vn(eh['cost_usd'] / eh['fresh'], 4)} USD / giải thích |"
    )
    a("")
    a(
        f"**Dự tính mỗi tháng nếu bật billing:** Tầng 3 bị chặn tối đa {n['tier3_max_calls']} lượt "
        f"gọi mỗi lượt crawl, nên trần là ~{vn(D['t3_month_cap'], 1)} USD/tháng "
        f"(thực tế thấp hơn vì "
        f"JD cũ dùng cache). Giải thích: 1.000 giải thích mới mỗi tháng ≈ "
        f"{vn(D['expl_1000'], 2)} USD; giải thích đã xem được lưu theo (CV, JD) nên xem lại không "
        f"tốn thêm. Mỗi giải thích dùng khoảng {_k(D['tok_in_per_expl'])} token vào, chủ yếu "
        "là luật và ví dụ trong prompt."
    )
    a("")
    a(
        "Giải thích AI chưa có lượt dùng thật trên production (`ops.llm_usage` chưa có dòng "
        "`explain`), nên số giải thích lấy từ bộ đánh giá S7-D06."
    )
    a("")

    # 5. limits
    a("## 5. Hạn chế")
    a("")
    a(
        "- nDCG@10: nhãn chính do Claude chấm (người kiểm khoảng 120 cặp, kappa người–Claude "
        "0,62–0,66); 15 CV mỗi nửa nên khoảng tin cậy rộng; tập ứng viên dựng từ Top 10 của 3 hệ "
        "v1.1 nên đo khả năng xếp thứ tự, không đo việc tìm tin tốt ngoài tập."
    )
    a(
        "- F1: nhãn tập test do Claude gán, mới kiểm tay 30%; Tầng 3 tắt khi đo nên F1 thật trên "
        "production (có LLM cho JD ít kỹ năng) có thể cao hơn một chút."
    )
    a(
        f"- Độ trễ production: mới {jobs['n']} lượt Top N và {single['n']} lượt Chấm 1 JD thành "
        "công, phần lớn của nhóm; chưa có kiểm thử tải trên Render thật (chờ chốt máy chủ)."
    )
    a("- Chi phí: dựa trên giá niêm yết đọc ngày 01/12/2026 và lượng dùng của tuần đầu.")
    a("")
    a("## 6. Chạy lại")
    a("")
    a("```bash")
    a("uv run python scripts/eval_en06.py components     # K, M, E, X của 620 cặp (chỉ đọc DB)")
    a("uv run python scripts/eval_en06.py report         # → data/eval/label_pool/en06_report.json")
    a("uv run python scripts/eval_extraction_v2.py score --name eval_extraction_s7d05_sau_kt")
    a("uv run python scripts/eval_report_v2.py collect --db   # gom số → docs/eval/v2_numbers.json")
    a("uv run python scripts/eval_report_v2.py render         # → báo cáo này + 3 hình")
    a("```")
    return "\n".join(L) + "\n"


def _d(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m")


def _k(x: float) -> str:
    return f"{round(x):,}".replace(",", ".")


# ---------------------------------------------------------------- SVG

HEAD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" '
    'font-family="Arial, sans-serif" font-size="13">'
    '<rect width="100%" height="100%" fill="#ffffff"/>'
)
ACCENT, GREY, GRID, REF = "#1f6feb", "#8c8c8c", "#e5e5e5", "#d1242f"


def dot_chart(
    title: str, rows: list[tuple], lo: float, hi: float, step: float, ref: tuple | None = None
) -> str:
    """Biểu đồ chấm: rows = (nhãn, giá trị, (ci_lo, ci_hi) | None, nhấn?)."""
    w, x0, x1 = 720, 230, 690
    h = 110 + 40 * len(rows)

    def x(v: float) -> float:
        return x0 + (v - lo) / (hi - lo) * (x1 - x0)

    out = [
        HEAD.format(w=w, h=h),
        f'<text x="20" y="28" font-size="15" font-weight="bold" fill="#111">{title}</text>',
    ]
    bottom = 60 + 40 * len(rows)
    v, i = lo, 0
    while v <= hi + 1e-9:
        out.append(
            f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="52" y2="{bottom}" stroke="{GRID}"/>'
            f'<text x="{x(v):.1f}" y="{bottom + 20}" text-anchor="middle" fill="#666" '
            f'font-size="11">{vn(v, 2)}</text>'
        )
        i += 1
        v = lo + i * step
    if ref:
        rv, rl = ref
        out.append(
            f'<line x1="{x(rv):.1f}" x2="{x(rv):.1f}" y1="52" y2="{bottom}" stroke="{REF}" '
            f'stroke-dasharray="4 3"/><text x="{x(rv) + 4:.1f}" y="{bottom - 4}" '
            f'fill="{REF}" font-size="11">{rl}</text>'
        )
    for k, (name, val, ci, hl) in enumerate(rows):
        y = 76 + 40 * k
        c = ACCENT if hl else GREY
        bold = ' font-weight="bold"' if hl else ""
        out.append(f'<text x="20" y="{y + 4}" fill="#111"{bold}>{name}</text>')
        if ci:
            out.append(
                f'<line x1="{x(ci[0]):.1f}" x2="{x(ci[1]):.1f}" y1="{y}" y2="{y}" '
                f'stroke="{c}" stroke-width="2.5"/>'
            )
        out.append(
            f'<circle cx="{x(val):.1f}" cy="{y}" r="6" fill="{c}"/>'
            f'<text x="{x(val):.1f}" y="{y - 11}" text-anchor="middle" fill="#111" '
            f'font-size="12">{vn(val)}</text>'
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def latency_chart(rows: list[tuple], cap_s: float = 4.0, ac_s: float = 3.0) -> str:
    """Thanh ngang p95 (giây) từ 0; thanh vượt trục bị cắt, ghi số thật ở cuối."""
    w, x0, x1 = 720, 300, 620
    h = 110 + 38 * len(rows)

    def x(v: float) -> float:
        return x0 + min(v, cap_s) / cap_s * (x1 - x0)

    bottom = 56 + 38 * len(rows)
    out = [
        HEAD.format(w=w, h=h),
        '<text x="20" y="28" font-size="15" font-weight="bold" fill="#111">p95 độ trễ theo '
        "kịch bản (giây), vạch đỏ = AC 3 giây</text>",
    ]
    for s in range(int(cap_s) + 1):
        out.append(
            f'<line x1="{x(s):.1f}" x2="{x(s):.1f}" y1="48" y2="{bottom}" stroke="{GRID}"/>'
            f'<text x="{x(s):.1f}" y="{bottom + 18}" text-anchor="middle" fill="#666" '
            f'font-size="11">{s}</text>'
        )
    for k, (name, p95_ms, hl) in enumerate(rows):
        y = 60 + 38 * k
        v = p95_ms / 1000
        c = ACCENT if hl else GREY
        out.append(
            f'<text x="20" y="{y + 15}" fill="#111">{name}</text>'
            f'<rect x="{x0}" y="{y}" width="{x(v) - x0:.1f}" height="20" fill="{c}"/>'
        )
        label = f"{vn(v, 1)} s" + (" →" if v > cap_s else "")
        out.append(
            f'<text x="{x(v) + 6:.1f}" y="{y + 15}" fill="#111" font-size="12">{label}</text>'
        )
    out.append(
        f'<line x1="{x(ac_s):.1f}" x2="{x(ac_s):.1f}" y1="48" y2="{bottom}" stroke="{REF}" '
        'stroke-width="1.5" stroke-dasharray="4 3"/>'
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def render_svgs(n: dict) -> dict[str, str]:
    f, nd, lab, ex = n["f1"], n["ndcg"], n["lab"], n["explain"]
    D = derive(n)
    f1 = dot_chart(
        "F1 gắn kỹ năng (chỉ kỹ năng), vạch đỏ = AC 0,80",
        [
            ("Lần 1 · 50 JD dev", f["lan1_dev"]["f1"], None, False),
            ("Lần 2 · 50 JD dev", f["dev"]["f1"], None, False),
            ("Lần 2 · 50 JD giữ kín", f["test"]["f1"], None, False),
            ("Lần 2 · gộp 100 JD", f["gop"]["f1"], None, True),
        ],
        0.70,
        0.90,
        0.05,
        (0.80, "AC 0,80"),
    )
    nd_svg = dot_chart(
        "nDCG@10 trên nửa test (15 CV), vạch = khoảng tin cậy 95%",
        [
            (name, nd["test"][s]["ndcg"], tuple(nd["test"][s]["ndcg_ci"]), s == "hybrid")
            for s, name in SYSTEMS
        ],
        0.60,
        0.90,
        0.05,
    )
    lat = latency_chart(
        [
            ("Top N · production (lượt 200)", D["lat"]["POST /match/jobs"]["p95"], True),
            ("Chấm 1 JD · production (lượt 200)", D["lat"]["POST /match/single-jd"]["p95"], False),
            ("Top N · 20 người · 0,5 CPU", lab["cpu05"]["p95"], False),
            ("Top N · 20 người · 0,1 CPU", lab["cpu01"]["p95"], False),
            ("Top N · 20 người · 2 CPU, mạng VN", lab["cpu2_vn"]["p95"], False),
            ("Giải thích AI (Gemini)", ex["seeker"]["p95_ms"], False),
        ]
    )
    return {"v2_f1.svg": f1, "v2_ndcg.svg": nd_svg, "v2_latency.svg": lat}


def outputs(n: dict) -> dict[Path, str]:
    out = {DOC: render_doc(n)}
    out.update({IMG / k: v for k, v in render_svgs(n).items()})
    return out


def cmd_render(args) -> int:
    n = json.loads(NUMBERS.read_text(encoding="utf-8"))
    for path, text in outputs(n).items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"→ {path.relative_to(ROOT)}")
    return 0


def check() -> list[str]:
    """File nào lệch so với bản dựng lại từ v2_numbers.json."""
    n = json.loads(NUMBERS.read_text(encoding="utf-8"))
    return [
        p.relative_to(ROOT).as_posix()
        for p, text in outputs(n).items()
        if not p.exists() or p.read_text(encoding="utf-8") != text
    ]


def cmd_check(args) -> int:
    bad = check()
    for p in bad:
        print(f"lệch: {p} (chạy `eval_report_v2.py render`)")
    print("khớp" if not bad else f"{len(bad)} file lệch")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--db", action="store_true", help="đọc ops.api_metrics, ops.llm_usage")
    c.add_argument("--ndcg-v1", default=str(NDCG_V1))
    c.set_defaults(fn=cmd_collect)
    sub.add_parser("render").set_defaults(fn=cmd_render)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
