"""S8-D01 (EN-08): báo cáo đánh giá cuối — F1, nDCG@10, P@10, độ trễ, chi phí, UAT, hạn chế.

    uv run python scripts/eval_report_final.py collect --db [--since 2026-12-21] \\
        [--k6 data/perf/k6_summary.json] [--uat docs/eval/uat_summary.json]
    uv run python scripts/eval_report_final.py render   # JSON → báo cáo .md + 4 hình SVG
    uv run python scripts/eval_report_final.py check    # báo cáo/hình có khớp JSON không

Cùng cách làm với báo cáo v2 (scripts/eval_report_v2.py, dùng lại phần gom số và vẽ hình): mọi con
số trong `docs/eval/bao_cao_danh_gia_cuoi.md` sinh từ `final_numbers.json`, kể cả cột "Đạt?" của
bảng tóm tắt (so với AC ở `AC` bên dưới). JSON chỉ có số tổng hợp, không có CV, JD hay người dùng.

Nguồn của `collect` (ngoài các nguồn của v2):
  Guard        data/eval/explain/control.json (90 câu sửa có chủ ý, `eval_explain.py control`)
  Production   --db: ops.api_metrics, ops.llm_usage, app.feedback, app.match_requests
               (chỉ đọc; --since giới hạn từ ngày đóng băng tính năng)
  Tải 20 người --k6: file `k6 run --summary-export` trên máy chủ đã chốt (S7-T06); không có thì
               dùng số Docker S7-D04 (LAB_PERF)
  UAT          --uat: số tổng hợp người điều phối điền (mẫu docs/eval/uat_summary.example.json)
Chạy lại `collect` không có --db / --k6 / --uat thì giữ phần tương ứng của lần trước.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from scripts.eval_report_v2 import (  # noqa: E402
    EXPLAIN,
    FAMILY_VI,
    LAB_PERF,
    NDCG_V1,
    SOURCE_VI,
    SYSTEMS,
    TIER3_MAX_CALLS,
    _explain_run,
    _k,
    collect_f1,
    collect_ndcg,
    dot_chart,
    latency_chart,
    ms,
    pval,
    sec,
    vn,
)

DOC = ROOT / "docs" / "eval" / "bao_cao_danh_gia_cuoi.md"
NUMBERS = ROOT / "docs" / "eval" / "final_numbers.json"
IMG = ROOT / "docs" / "eval" / "img"
CONTROL_JSON = EXPLAIN / "control.json"
# S7-D04 (reports/s7_d04_perf.md mục 3c, PR #771): dựng kho tin lúc máy thức dậy.
COLD_START = {
    "prod_before_s": 41.6,  # load_seconds trên Render, trước #771
    "docker01_before_s": [84, 97],  # Docker 0,1 CPU, 3 lần đo
    "docker01_after_s": [51, 53],
}
# Ngưỡng AC dùng cho cột "Đạt?" của bảng tóm tắt.
AC = {
    "f1": 0.80,
    "p95_ms": 3000,
    "jd_parse_ms": 10000,
    "fabricated": 0,
    "uat_seekers": 8,
    "uat_hr": 2,
}
MATCH_EPS = ("POST /match/jobs", "POST /match/single-jd", "POST /match/hr-rank")
ENDPOINT_VI = {
    "POST /match/jobs": "Việc phù hợp (Top N)",
    "POST /match/single-jd": "Chấm 1 JD",
    "POST /match/hr-rank": "HR xếp hạng ứng viên",
    "POST /explain": "Giải thích AI",
    "POST /cv/parse": "Đọc CV",
    "POST /jd/parse": "HR đọc JD",
    "POST /hr/cv-batches/{batch_id}/process": "HR gửi lô CV đi đọc",
}
UAT_FIELDS = ("seekers", "hr", "sessions", "satisfaction", "bugs")


def systems(nd: dict) -> list[tuple[str, str]]:
    """SYSTEMS của báo cáo v2, riêng hệ hybrid mang phiên bản ranker đã đo (v1.2 → v1.3…)."""
    v = nd["ranker"].removeprefix("ranker-")
    return [(s, f"Hybrid {v}" if s == "hybrid" else name) for s, name in SYSTEMS]


def _skill_floor(ranker: str) -> dict | None:
    """Sàn kỹ năng của config/ranker_config.yaml nếu đúng phiên bản đã đo nDCG."""
    cfg = yaml.safe_load((ROOT / "config" / "ranker_config.yaml").read_text(encoding="utf-8"))
    return cfg.get("skill_floor") if cfg.get("version") == ranker else None


# ---------------------------------------------------------------- collect

PROD_LATENCY_SQL = """
select endpoint, count(*) n,
       percentile_cont(0.5) within group (order by latency_ms) p50,
       percentile_cont(0.95) within group (order by latency_ms) p95, max(latency_ms) mx
from ops.api_metrics where status = 200 and endpoint like 'POST %%' and at >= %(since)s
group by 1 order by 2 desc"""
PROD_STATUS_SQL = """
select endpoint, status, count(*) from ops.api_metrics
where endpoint like 'POST %%' and at >= %(since)s group by 1, 2 order by 1, 2"""
PROD_RANGE_SQL = """
select min(at)::date, max(at)::date, count(*) from ops.api_metrics where at >= %(since)s"""
LLM_SQL = """
select purpose, count(*) filter (where not cache_hit), count(*) filter (where cache_hit),
       coalesce(sum(input_tokens) filter (where not cache_hit), 0),
       coalesce(sum(output_tokens) filter (where not cache_hit), 0), coalesce(sum(cost_usd), 0),
       count(distinct at::date)
from ops.llm_usage where at >= %(since)s group by 1 order by 1"""
FEEDBACK_SQL = """
select kind, count(*) from app.feedback where created_at >= %(since)s group by 1 order by 1"""
USERS_SQL = """
select kind::text, count(*), count(distinct requester_id) from app.match_requests
where created_at >= %(since)s group by 1 order by 1"""


def collect_prod(since: str) -> dict:
    """Chỉ đọc: transaction read only, không ghi gì vào production."""
    import psycopg

    from ingestion.crawl import load_env_file

    load_env_file(("DATABASE_URL",))
    p = {"since": since}
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("set transaction read only")
        lo, hi, total = conn.execute(PROD_RANGE_SQL, p).fetchone()
        lat = conn.execute(PROD_LATENCY_SQL, p).fetchall()
        status = conn.execute(PROD_STATUS_SQL, p).fetchall()
        llm = conn.execute(LLM_SQL, p).fetchall()
        fb = dict(conn.execute(FEEDBACK_SQL, p).fetchall())
        users = conn.execute(USERS_SQL, p).fetchall()
    st: dict[str, dict[str, int]] = {}
    for e, s, c in status:
        st.setdefault(e, {})[str(s)] = c
    return {
        "from": lo.isoformat(),
        "to": hi.isoformat(),
        "requests": total,
        "latency": [
            {"endpoint": e, "n": n, "p50": round(p50), "p95": round(p95), "max": mx}
            for e, n, p50, p95, mx in lat
        ],
        "status": st,
        "llm": {
            pur: {
                "calls": c,
                "hits": h,
                "tokens_in": ti,
                "tokens_out": to,
                "cost_usd": round(float(cost), 6),
                "days": days,
            }
            for pur, c, h, ti, to, cost, days in llm
        },  # fmt: skip
        "feedback": fb,
        "match_requests": {k: {"n": n, "users": u} for k, n, u in users},
    }


def collect_control() -> dict:
    d = json.loads(CONTROL_JSON.read_text(encoding="utf-8"))
    return {"caught": sum(d["caught"].values()), "total": sum(d["total"].values())}


def collect_k6(path: Path) -> dict:
    """Tóm tắt `k6 run --summary-export`: p50/p95/max của http_req_duration, tỷ lệ lỗi."""
    m = json.loads(path.read_text(encoding="utf-8"))["metrics"]
    dur = m["http_req_duration"]
    dur = dur.get("values", dur)  # k6 ≥ 0.4x lồng số trong "values"
    failed = m.get("http_req_failed", {})
    failed = failed.get("values", failed)
    vus = m.get("vus_max", {})
    vus = vus.get("values", vus)
    reqs = m.get("http_reqs", {})
    reqs = reqs.get("values", reqs)
    return {
        "p50": round(dur.get("med", 0)),
        "p95": round(dur["p(95)"]),
        "max": round(dur.get("max", 0)),
        "error_rate": round(failed.get("rate", failed.get("value", 0)), 4),
        "vus": vus.get("max", vus.get("value")),
        "requests": reqs.get("count"),
    }


def collect_uat(path: Path) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in UAT_FIELDS if k not in d]
    if missing:
        raise ValueError(f"{path}: thiếu {missing}")
    return {k: d[k] for k in (*UAT_FIELDS, "note") if k in d}


def cmd_collect(args) -> int:
    old = json.loads(NUMBERS.read_text(encoding="utf-8")) if NUMBERS.exists() else {}
    if not args.db and "prod" not in old:
        print("chưa có số production: chạy với --db")
        return 2
    nd = collect_ndcg(Path(args.ndcg_v1))
    nd["skill_floor"] = _skill_floor(nd["ranker"])
    out = {
        "as_of": date.today().isoformat(),
        "f1": collect_f1(),
        "ndcg": nd,
        "explain": {"seeker": _explain_run("explain-v7"), "hr": _explain_run("explain-v7-hr")},
        "guard": collect_control(),
        "prod": collect_prod(args.since) if args.db else old["prod"],
        "lab": LAB_PERF,
        "cold_start": COLD_START,
        "k6": collect_k6(Path(args.k6)) if args.k6 else old.get("k6"),
        "uat": collect_uat(Path(args.uat)) if args.uat else old.get("uat"),
        "tier3_max_calls": TIER3_MAX_CALLS,
    }
    NUMBERS.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {NUMBERS.relative_to(ROOT)}")
    return 0


# ---------------------------------------------------------------- derive


def _range(xs: list) -> str:
    return f"{xs[0]}–{xs[1]} s" if xs[0] != xs[1] else f"{xs[0]} s"


def derive(n: dict) -> dict:
    """Số suy ra từ JSON (tỷ lệ, chi phí mỗi lượt, dự tính, đạt/không) — không gõ tay."""
    prod = n["prod"]
    lat = {r["endpoint"]: r for r in prod["latency"]}
    st = prod["status"]
    match_total = sum(sum(st.get(e, {}).values()) for e in MATCH_EPS)
    match_ok = sum(st.get(e, {}).get("200", 0) for e in MATCH_EPS)
    match_503 = sum(st.get(e, {}).get("503", 0) for e in MATCH_EPS)
    llm = prod["llm"]
    t3 = llm.get("jd_extract", {"calls": 0, "hits": 0, "cost_usd": 0.0})
    ex_prod = llm.get("explain", {"calls": 0, "hits": 0, "cost_usd": 0.0})
    ex = n["explain"]["seeker"]
    per_expl = ex["cost_usd"] / ex["fresh"]
    per_call = t3["cost_usd"] / t3["calls"] if t3["calls"] else 0.0
    served = st.get("POST /explain", {}).get("200", 0)
    wrong = prod["feedback"].get("explanation_wrong", 0)
    jobs = lat.get("POST /match/jobs")
    f1 = n["f1"]["gop"]["f1"]
    fab = ex["fabricated"] + n["explain"]["hr"]["fabricated"]
    uat = n.get("uat")
    k6 = n.get("k6")
    return {
        "lat": lat,
        "match_total": match_total,
        "match_ok": match_ok,
        "match_503": match_503,
        "t3": t3,
        "t3_per_call": per_call,
        "t3_month_cap": per_call * n["tier3_max_calls"] * 30,
        "ex_prod": ex_prod,
        "per_expl": per_expl,
        "expl_1000": per_expl * 1000,
        "served": served,
        "wrong": wrong,
        "wrong_rate": wrong / served if served else None,
        "ok_f1": f1 >= AC["f1"],
        "ok_ndcg": n["ndcg"]["diff"]["hybrid-bm25"]["p"] < 0.05
        and n["ndcg"]["diff"]["hybrid-bm25"]["d"] > 0,
        "ok_p95": jobs is not None and jobs["p95"] <= AC["p95_ms"],
        "ok_load": k6 is not None and k6["p95"] <= AC["p95_ms"],
        "ok_fab": fab <= AC["fabricated"],
        "ok_guard": n["guard"]["caught"] == n["guard"]["total"],
        "fab": fab,
        "ok_uat": uat is not None
        and uat["seekers"] >= AC["uat_seekers"]
        and uat["hr"] >= AC["uat_hr"],
        "uat_high_open": None if uat is None else uat["bugs"].get("cao", {}).get("open"),
    }


# ---------------------------------------------------------------- render


def yes(ok: bool, extra: str = "") -> str:
    return ("Đạt" if ok else "**Chưa đạt**") + (f", {extra}" if extra else "")


def _d(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def render_doc(n: dict) -> str:  # noqa: C901 — một hàm dựng cả báo cáo, đọc từ trên xuống
    f, nd, lab, ex, prod = n["f1"], n["ndcg"], n["lab"], n["explain"], n["prod"]
    D = derive(n)
    t = nd["test"]
    jobs = D["lat"].get("POST /match/jobs")
    k6, uat, cs = n.get("k6"), n.get("uat"), n["cold_start"]
    L: list[str] = []
    a = L.append
    a("# Báo cáo đánh giá cuối (EN-08)")
    a("")
    a(
        f"Số liệu chốt ngày {_d(n['as_of'])} · Duy · Story EN-08 (#431), task S8-D01 (#595) · "
        "Các bản trước: [v1](bao_cao_danh_gia_v1.md), [v2](bao_cao_danh_gia_v2.md)"
    )
    a("")
    a(
        "> Mọi con số trong file này, kể cả cột “Đạt?”, sinh từ [`final_numbers.json`]"
        "(final_numbers.json) bằng `scripts/eval_report_final.py render`; test "
        "`test_eval_report_final.py` kiểm báo cáo khớp JSON."
    )
    a("")

    # -- tóm tắt
    a("## Tóm tắt")
    a("")
    a("| Chỉ số | Kết quả | AC | Đạt? |")
    a("|---|---|---|---|")
    a(
        f"| F1 gắn kỹ năng, gộp 100 JD | **{vn(f['gop']['f1'])}** (50 JD giữ kín: "
        f"{vn(f['test']['f1'])}) | ≥ {vn(AC['f1'], 2)} (US-10) | {yes(D['ok_f1'])} |"
    )
    a(
        f"| nDCG@10 hybrid {nd['ranker']}, nửa test 15 CV | **{vn(t['hybrid']['ndcg'])}** "
        f"[{vn(t['hybrid']['ndcg_ci'][0])}; {vn(t['hybrid']['ndcg_ci'][1])}] | hơn BM25-only có "
        f"ý nghĩa thống kê (EN-06) | {yes(D['ok_ndcg'])} (+{vn(nd['diff']['hybrid-bm25']['d'])}, "
        f"p {pval(nd['diff']['hybrid-bm25']['p'])}) |"
    )
    a(
        f"| P@10 hybrid, nửa test | **{vn(t['hybrid']['p'])}** (BM25-only {vn(t['bm25']['p'])}) "
        "| — (đo kèm) | — |"
    )
    if jobs:
        a(
            f"| p95 Top N production, lượt thành công | **{sec(jobs['p95'])}** ({jobs['n']} lượt) "
            f"| ≤ 3 s (EN-07) | {yes(D['ok_p95'])} |"
        )
    if k6:
        a(
            f"| p95 Top N, {k6['vus']} người đồng thời (k6) | **{sec(k6['p95'])}**, lỗi "
            f"{vn(100 * k6['error_rate'], 1)}% | ≤ 3 s (EN-07) | {yes(D['ok_load'])} |"
        )
    else:
        a(
            f"| p95 Top N, 20 người đồng thời (Docker) | {sec(lab['cpu05']['p95'])} ở 0,5 CPU · "
            f"{sec(lab['cpu01']['p95'])} ở 0,1 CPU | ≤ 3 s (EN-07) | Chỉ đạt khi ≥ 0,5 CPU "
            "(chưa đo k6 trên máy chủ thật) |"
        )
    a(
        f"| Giải thích AI: kỹ năng bịa (60 mẫu) · Guard bắt câu sửa | **{D['fab']}** · "
        f"**{n['guard']['caught']}/{n['guard']['total']}** | 0 kỹ năng bịa (US-14, US-30) | "
        f"{yes(D['ok_fab'] and D['ok_guard'])} |"
    )
    a(
        f"| Chi phí LLM | ~{vn(D['per_expl'], 4)} USD / giải thích · "
        f"~{vn(D['t3_per_call'], 4)} USD / JD gọi Tầng 3 | gói miễn phí Gemini | — |"
    )
    if uat:
        a(
            f"| UAT: người tham gia | **{uat['seekers']}** người tìm việc + **{uat['hr']}** HR | "
            f"≥ {AC['uat_seekers']} + {AC['uat_hr']} (US-33) | {yes(D['ok_uat'])} |"
        )
        a(
            f"| UAT: lỗi mức cao còn mở (matching/AI) | **{D['uat_high_open']}** | 0 (S8-D03) | "
            f"{yes(D['uat_high_open'] == 0)} |"
        )
    else:
        a("| UAT (US-33) | chờ buổi UAT 22/12 | ≥ 8 người tìm việc + 2 HR | — |")
    a("")

    # -- 1. F1
    a("## 1. F1 gắn kỹ năng cho JD")
    a("")
    a(
        "Đơn vị chấm: cặp (JD, kỹ năng) có mức bắt buộc / ưu tiên. 50 JD dev (S2-D07) + 50 JD giữ "
        "kín lấy từ tin đang mở (S7-D05), nhãn chuẩn của tập giữ kín commit trước khi sửa từ "
        f"điển. Mô hình `{f['model_version']}`, Tầng 3 (LLM) tắt khi đo."
    )
    a("")
    a("![F1](img/final_f1.svg)")
    a("")
    a("| Tập | Precision | Recall | F1 | Đúng / máy / chuẩn |")
    a("|---|---|---|---|---|")
    f1_rows = (
        ("Lần 1 · 50 JD dev", "lan1_dev"),
        ("Lần 2 · 50 JD dev", "dev"),
        ("Lần 2 · 50 JD giữ kín", "test"),
        ("**Lần 2 · gộp 100 JD**", "gop"),
    )
    for name, k in f1_rows:
        s = f[k]
        a(
            f"| {name} | {vn(s['precision'])} | {vn(s['recall'])} | {vn(s['f1'])} | "
            f"{s['tp']} / {s['pred']} / {s['gold']} |"
        )
    a("")
    fam = sorted(f["test_family"].items(), key=lambda kv: -kv[1])
    a("F1 tập giữ kín theo nhóm nghề: " + " · ".join(f"{k} {vn(v)}" for k, v in fam) + ".")
    a("")
    src = sorted(f["test_source"].items(), key=lambda kv: -kv[1])
    a("Theo nguồn: " + " · ".join(f"{SOURCE_VI.get(k, k)} {vn(v)}" for k, v in src) + ".")
    a("")
    a(
        "Precision cao (≥ 0,94) còn recall ~0,73: lỗi chủ yếu là bỏ sót — kỹ năng ngoài từ điển "
        "hoặc cách viết lạ. Tầng 3 (LLM) chỉ chạy cho JD ít hơn 3 kỹ năng nên không bù phần này."
    )
    a("")

    # -- 2. xếp hạng
    a("## 2. Xếp hạng: nDCG@10 và P@10")
    a("")
    w = nd["weights"]
    a(
        "620 cặp CV–JD gán nhãn mức phù hợp 0–3 (EN-04), 30 CV chia đôi dev/test theo CV; số dưới "
        f"đây là nửa test (15 CV). Trọng số {nd['ranker']}: K {vn(w['K'], 2)} · M {vn(w['M'], 2)} "
        f"· E {vn(w['E'], 2)} · X {vn(w['X'], 2)}"
        + (
            f"; sàn kỹ năng: tin CV khớp dưới {round(100 * sf['min_m'])}% kỹ năng (M < "
            f"{vn(sf['min_m'], 1)}) bị trừ {sf['penalty']} điểm"
            if (sf := nd.get("skill_floor"))
            else ""
        )
        + ". P@10 = tỷ lệ tin trong Top 10 có nhãn ≥ 2. "
        "Khoảng tin cậy 95% bằng bootstrap theo CV, p của phép kiểm hoán vị ghép cặp."
    )
    a("")
    a("![nDCG@10](img/final_ndcg.svg)")
    a("")
    a("![P@10](img/final_p10.svg)")
    a("")
    a("| Hệ | nDCG@10 [KTC 95%] | P@10 [KTC 95%] | Người: xếp đúng thứ tự |")
    a("|---|---|---|---|")
    for s, name in systems(nd):
        r = t[s]
        b = "**" if s == "hybrid" else ""
        a(
            f"| {b}{name}{b} | {b}{vn(r['ndcg'])}{b} [{vn(r['ndcg_ci'][0])}; "
            f"{vn(r['ndcg_ci'][1])}] | {vn(r['p'])} [{vn(r['p_ci'][0])}; {vn(r['p_ci'][1])}] | "
            f"{vn(nd['human'][s])} |"
        )
    a("")
    dif = nd["diff"]
    a(
        f"Hybrid {nd['ranker']} hơn BM25-only {vn(dif['hybrid-bm25']['d'])} (p "
        f"{pval(dif['hybrid-bm25']['p'])}), hơn hybrid v1.1 {vn(dif['hybrid-hybrid_v11']['d'])} "
        f"(p {pval(dif['hybrid-hybrid_v11']['p'])}), hơn vector-only "
        f"{vn(dif['hybrid-vector']['d'])} (p {pval(dif['hybrid-vector']['p'])}, chưa có ý nghĩa "
        f"thống kê). Cột “Người” là tỷ lệ cặp tin xếp đúng thứ tự trên {nd['human_pairs']} cặp "
        "do người chấm."
    )
    a("")
    a("nDCG@10 theo nhóm nghề của CV (cả 30 CV, nhóm ít CV dao động mạnh):")
    a("")
    a("| Nhóm | Số CV | BM25-only | Vector-only | Hybrid |")
    a("|---|---|---|---|---|")
    for fk, v in nd["family"].items():
        a(
            f"| {FAMILY_VI.get(fk, fk)} | {v['cvs']} | {vn(v['bm25'])} | {vn(v['vector'])} | "
            f"{vn(v['hybrid'])} |"
        )
    a("")

    # -- 3. độ trễ
    a("## 3. Độ trễ")
    a("")
    a("![p95](img/final_latency.svg)")
    a("")
    a(
        f"**Production** (Render Free 0,1 CPU, {_d(prod['from'])} → {_d(prod['to'])}, "
        f"{prod['requests']} request, chỉ lượt trả 200):"
    )
    a("")
    a("| Chức năng | Số lượt | p50 | p95 | Lâu nhất |")
    a("|---|---|---|---|---|")
    for r in prod["latency"]:
        a(
            f"| {ENDPOINT_VI.get(r['endpoint'], r['endpoint'])} | {r['n']} | {ms(r['p50'])} | "
            f"{ms(r['p95'])} | {ms(r['max'])} |"
        )
    a("")
    jd = D["lat"].get("POST /jd/parse")
    if jd and jd["p95"] > AC["jd_parse_ms"]:
        a(
            f"HR đọc JD: p95 {ms(jd['p95'])} trên {jd['n']} lượt, vượt AC ≤ "
            f"{AC['jd_parse_ms'] // 1000} s của S5-D03 (đo local p95 44 ms, chưa gồm Tầng 3). "
            "Cần tách thời gian máy thức dậy và Tầng 3 (LLM) bằng `scripts/bench_jd_parse.py` "
            "trên Render."
        )
        a("")
    if D["match_total"]:
        a(
            f"Lượt chấm (Top N, Chấm 1 JD, HR xếp hạng): {D['match_ok']}/{D['match_total']} trả "
            f"200; {D['match_503']} lượt ({round(100 * D['match_503'] / D['match_total'])}%) "
            "nhận 503 `engine_warming` vì máy đang thức dậy sau 15 phút không dùng."
        )
        a("")
    a("**Máy thức dậy** (dựng kho tin trong RAM, S7-D04):")
    a("")
    a("| Đo | Trước tối ưu | Sau tối ưu (#771) |")
    a("|---|---|---|")
    a(f"| Docker 0,1 CPU | {_range(cs['docker01_before_s'])} | {_range(cs['docker01_after_s'])} |")
    a(f"| Render (production) | {vn(cs['prod_before_s'], 1)} s | đo lại sau khi deploy |")
    a("")
    a("**20 người đồng thời:**")
    a("")
    if k6:
        a(
            f"k6 trên máy chủ đã chốt: {k6['vus']} người ảo, {k6['requests']} request, p50 "
            f"{ms(k6['p50'])}, p95 {ms(k6['p95'])}, lâu nhất {ms(k6['max'])}, lỗi "
            f"{vn(100 * k6['error_rate'], 1)}%."
        )
        a("")
    a("| Máy (Docker, S7-D04) | p50 | p95 | CPU / lượt |")
    a("|---|---|---|---|")
    for key, name in (("cpu05", "0,5 CPU"), ("cpu01", "0,1 CPU"), ("cpu2_vn", "2 CPU, mạng VN")):
        r = lab[key]
        p50 = ms(r["p50"]) if r["p50"] else "—"
        a(f"| {name} | {p50} | {ms(r['p95'])} | {r['cpu_ms']} ms |")
    a("")

    # -- 4. giải thích
    a("## 4. Giải thích AI")
    a("")
    a("| Bộ đánh giá (prompt explain-v7) | Người tìm việc | Nhà tuyển dụng |")
    a("|---|---|---|")
    s_, h_ = ex["seeker"], ex["hr"]
    a(f"| Số mẫu | {s_['samples']} | {h_['samples']} |")
    a(f"| Kỹ năng bịa sau Guard | {s_['fabricated']} | {h_['fabricated']} |")
    a(f"| LLM viết / mẫu cứng | {s_['llm']} / {s_['template']} | {h_['llm']} / {h_['template']} |")
    a(f"| p50 / p95 | {ms(s_['p50_ms'])} / {ms(s_['p95_ms'])} | "
      f"{ms(h_['p50_ms'])} / {ms(h_['p95_ms'])} |")  # fmt: skip
    a("")
    a(
        f"Guard bắt {n['guard']['caught']}/{n['guard']['total']} câu bị sửa có chủ ý (chèn kỹ "
        "năng ngoài bảng, khai sai mức bằng chứng, nói kỹ năng thiếu như điểm hợp)."
    )
    a("")
    exp = D["ex_prod"]
    if D["served"] or exp["calls"]:
        rate = "—" if D["wrong_rate"] is None else f"{vn(100 * D['wrong_rate'], 1)}%"
        a(
            f"Trên production: {D['served']} lượt giải thích trả 200, {exp['calls']} lượt gọi "
            f"Gemini, {exp['hits']} lượt dùng cache; {D['wrong']} lượt bấm “Giải thích này sai” "
            f"({rate} số lượt xem)."
        )
    else:
        a("Trên production chưa có lượt giải thích nào được ghi (`ops.llm_usage`, `/explain`).")
    a("")

    # -- 5. chi phí
    a("## 5. Chi phí LLM")
    a("")
    a("| Dùng cho | Lượt gọi | Cache | Token vào / ra | Chi phí (USD) | Số ngày |")
    a("|---|---|---|---|---|---|")
    for pur, v in prod["llm"].items():
        name = {"jd_extract": "Tầng 3 gắn kỹ năng JD", "explain": "Giải thích AI"}.get(pur, pur)
        a(
            f"| {name} | {v['calls']} | {v['hits']} | {_k(v['tokens_in'])} / "
            f"{_k(v['tokens_out'])} | {vn(v['cost_usd'], 4)} | {v['days']} |"
        )
    a("")
    a(
        f"Mỗi giải thích ~{vn(D['per_expl'], 4)} USD (~{vn(D['expl_1000'], 2)} USD / 1.000 lượt), "
        f"mỗi JD gọi Tầng 3 ~{vn(D['t3_per_call'], 4)} USD; trần {n['tier3_max_calls']} lượt Tầng "
        f"3 mỗi lần crawl → tối đa ~{vn(D['t3_month_cap'], 1)} USD / tháng. Giá theo bảng giá "
        "trả phí của Gemini; dự án dùng gói miễn phí nên thực trả 0."
    )
    a("")

    # -- 6. UAT
    a("## 6. Dùng thử với người dùng thật (UAT, US-33)")
    a("")
    if uat:
        a(
            f"{uat['sessions']} buổi, {uat['seekers']} người tìm việc + {uat['hr']} HR. Điểm hài "
            "lòng trung bình (thang 1–5):"
        )
        a("")
        a("| Tiêu chí | Điểm |")
        a("|---|---|")
        for k, v in uat["satisfaction"].items():
            a(f"| {k} | {vn(v, 1)} |")
        a("")
        a("| Mức lỗi (matching/AI) | Ghi nhận | Còn mở |")
        a("|---|---|---|")
        for k, v in uat["bugs"].items():
            a(f"| {k.replace('_', ' ')} | {v['found']} | {v['open']} |")
        a("")
        if uat.get("note"):
            a(uat["note"])
            a("")
    else:
        a(
            "Chờ UAT buổi 1 (22/12) và buổi 2. Sau buổi 2, người điều phối điền số tổng hợp theo "
            "mẫu `docs/eval/uat_summary.example.json`, rồi chạy `collect --uat` + `render`."
        )
        a("")

    # -- 7. hạn chế
    a("## 7. Hạn chế")
    a("")
    a(
        f"- **Nhãn đánh giá.** nDCG@10 dùng nhãn Claude chấm, người kiểm "
        f"{nd['human_pairs']} cặp; nhãn F1 tập giữ kín do Claude gán, kiểm tay 30%. Con số "
        "là ước lượng của chất lượng, không phải phán xét của người dùng."
    )
    a(
        "- **Cỡ mẫu nhỏ.** 15 CV mỗi nửa nên KTC nDCG@10 rộng khoảng ±0,04; hybrid chưa hơn "
        "vector-only có ý nghĩa thống kê. Nhóm nghề ít CV (Fullstack, Mobile, DevOps) chỉ 1–3 CV."
    )
    a(
        "- **Tập ứng viên của nDCG.** Dựng từ Top 10 của 3 hệ v1.1 nên đo khả năng xếp thứ tự "
        "trong tập đó, không đo việc tìm được tin tốt nằm ngoài."
    )
    a(
        "- **Tin khác nghề trong Top 10.** Với M có trọng số 0 và K, E dạng phân vị bão hòa ở "
        "nhóm đầu, ranker-v1.2 đưa tin Fullstack / IT chung vào hạng 3–10 của một CV Mobile "
        "(`uat_repro.py`, 03/12); nDCG trung bình không lộ ra. ranker-v1.3 thêm sàn kỹ năng: "
        "trên 7 CV thật số tin M < 0,2 trong Top 10 giảm 17 → 0 "
        "(`reports/s8_ranker_v13_san_ky_nang.md`). Còn lại: tin khớp 20–30% kỹ năng không bị "
        "trừ, tin không ghi kỹ năng (M không xác định) cũng không."
    )
    a(
        "- **Recall gắn kỹ năng ~0,73.** Kỹ năng ngoài từ điển và cách viết lạ bị bỏ sót; khoảng "
        "cách kỹ năng và M thiếu theo."
    )
    a(
        "- **Giải thích AI nói quá.** 2/20 giải thích thật nói “đáp ứng đúng yêu cầu” khi còn "
        "thiếu kỹ năng (S7-D06); Guard chặn kỹ năng bịa, chưa chặn cách nói này. Giải thích cho "
        "HR mới đọc ca ứng viên điểm cao."
    )
    a(
        "- **Hạ tầng miễn phí.** Render Free 0,1 CPU ngủ sau 15 phút: lượt đầu sau khi ngủ nhận "
        "503 trong lúc máy thức; 20 người đồng thời chỉ đạt AC 3 s khi ≥ 0,5 CPU."
    )
    a(
        "- **Lượng dùng thật ít.** Số production chủ yếu từ nhóm phát triển và buổi UAT; chi phí "
        "dựa trên giá niêm yết và lượng dùng ngắn ngày."
    )
    a("")

    # -- 8. chạy lại
    a("## 8. Chạy lại")
    a("")
    a("```bash")
    a("uv run python scripts/eval_en06.py components     # K, M, E, X của 620 cặp (chỉ đọc DB)")
    a("uv run python scripts/eval_en06.py report         # → data/eval/label_pool/en06_report.json")
    a("uv run python scripts/eval_explain.py control     # Guard 90 câu sửa có chủ ý")
    a("uv run python scripts/eval_report_final.py collect --db --since 2026-12-21 \\")
    a("    --k6 <k6_summary.json> --uat docs/eval/uat_summary.json")
    a("uv run python scripts/eval_report_final.py render  # → báo cáo này + 4 hình")
    a("```")
    a("")
    return "\n".join(L)


# ---------------------------------------------------------------- SVG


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
        (AC["f1"], "AC 0,80"),
    )
    nd_svg = dot_chart(
        "nDCG@10 trên nửa test (15 CV), vạch = khoảng tin cậy 95%",
        [
            (name, nd["test"][s]["ndcg"], tuple(nd["test"][s]["ndcg_ci"]), s == "hybrid")
            for s, name in systems(nd)
        ],
        0.60,
        0.90,
        0.05,
    )
    p_svg = dot_chart(
        "P@10 trên nửa test (15 CV), vạch = khoảng tin cậy 95%",
        [
            (name, nd["test"][s]["p"], tuple(nd["test"][s]["p_ci"]), s == "hybrid")
            for s, name in systems(nd)
        ],  # fmt: skip
        0.40,
        0.90,
        0.10,
    )
    rows = []
    for ep, name, hl in (("POST /match/jobs", "Top N · production", True),
                         ("POST /match/single-jd", "Chấm 1 JD · production", False),
                         ("POST /match/hr-rank", "HR xếp hạng · production", False),
                         ("POST /explain", "Giải thích AI · production", False)):  # fmt: skip
        if ep in D["lat"]:
            rows.append((name, D["lat"][ep]["p95"], hl))
    if n.get("k6"):
        rows.append((f"Top N · {n['k6']['vus']} người · k6", n["k6"]["p95"], True))
    rows += [
        ("Top N · 20 người · 0,5 CPU", lab["cpu05"]["p95"], False),
        ("Top N · 20 người · 0,1 CPU", lab["cpu01"]["p95"], False),
        ("Giải thích AI · bộ đánh giá", ex["seeker"]["p95_ms"], False),
    ]
    return {
        "final_f1.svg": f1,
        "final_ndcg.svg": nd_svg,
        "final_p10.svg": p_svg,
        "final_latency.svg": latency_chart(rows),
    }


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
    """File nào lệch so với bản dựng lại từ final_numbers.json."""
    n = json.loads(NUMBERS.read_text(encoding="utf-8"))
    return [
        p.relative_to(ROOT).as_posix()
        for p, text in outputs(n).items()
        if not p.exists() or p.read_text(encoding="utf-8") != text
    ]


def cmd_check(args) -> int:
    bad = check()
    for p in bad:
        print(f"lệch: {p} (chạy `eval_report_final.py render`)")
    print("khớp" if not bad else f"{len(bad)} file lệch")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--db", action="store_true", help="đọc ops.*, app.feedback (chỉ đọc)")
    c.add_argument("--since", default="2026-01-01", help="chỉ lấy số production từ ngày này")
    c.add_argument("--ndcg-v1", default=str(NDCG_V1))
    c.add_argument("--k6", help="file k6 --summary-export (S7-T06)")
    c.add_argument("--uat", help="số tổng hợp UAT (mẫu docs/eval/uat_summary.example.json)")
    c.set_defaults(fn=cmd_collect)
    sub.add_parser("render").set_defaults(fn=cmd_render)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
