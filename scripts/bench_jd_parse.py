"""S5-D03: đo /jd/parse trên tin thật (không ghi DB). AC #519 "Trả kết quả ≤ 10 giây".

    uv run python scripts/bench_jd_parse.py [--n 50]   # cần MATCHER_DATABASE_URL (.env)

1. Lấy N tin crawl đang mở ngẫu nhiên (seed cố định), ghép lại văn bản JD có tiêu đề mục
   (text_from_columns, như HR dán một JD đầy đủ) → parse_jd: đo thời gian.
2. So với dữ liệu đã lưu khi crawl: kỹ năng bắt buộc / ưu tiên (core.job_skills), số năm
   (years_exp_min), cấp bậc (seniority) — cùng bộ gắn kỹ năng nên phải gần như trùng.
3. 5 tin đầu ghi thành DOCX + PDF rồi đọc lại qua đường file của API (file_text + parse_jd).
Ghi data/eval/jd_parse/bench.json (số liệu, không có nội dung JD) và in bảng tóm tắt.
"""

import argparse
import io
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "data" / "eval" / "jd_parse"
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"  # có dấu tiếng Việt (macOS)

_SQL = """
select j.id, j.title, j.description, j.requirements, j.preferred, j.years_exp_min,
       j.seniority::text,
       coalesce(array_agg(s.slug || ':' || js.level::text) filter (where s.slug is not null), '{}')
  from core.jobs j
  left join core.job_skills js on js.job_id = j.id and js.level in ('required', 'preferred')
  left join ref.skills s on s.id = js.skill_id
 where j.origin = 'crawled' and j.status = 'open'
   and coalesce(j.description, '') || coalesce(j.requirements, '') <> ''
 group by j.id
"""


def _docx(text: str) -> bytes:
    from docx import Document

    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pdf(text: str) -> bytes | None:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen import canvas
    except ImportError:
        return None
    if not Path(FONT).exists():
        return None
    pdfmetrics.registerFont(TTFont("VN", FONT))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for line in text.splitlines():
        for k in range(0, max(len(line), 1), 95):
            c.setFont("VN", 10)
            c.drawString(40, y, line[k : k + 95])
            y -= 14
            if y < 40:
                c.showPage()
                y = 800
    c.save()
    return buf.getvalue()


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def main() -> int:
    from api.jd_input import file_text
    from api.settings import Settings
    from ingestion.crawl import load_env_file
    from ranking.engine import MatcherDB
    from ranking.jd_parse import parse_jd
    from ranking.single import JdError, text_from_columns
    from retrieval.text import Analyzer
    from skillkit.levels.pipeline import SKILLS_YAML, SkillLabeler
    from skillkit.taxonomy import load_taxonomy

    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50)
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_env_file(("MATCHER_DATABASE_URL",))
    db = MatcherDB(Settings().matcher_database_url)
    t = time.perf_counter()
    labeler, tax, analyzer = SkillLabeler.default(), load_taxonomy(SKILLS_YAML), Analyzer()
    t_load = time.perf_counter() - t
    with db.connect() as conn:
        rows = conn.execute(_SQL).fetchall()
    random.Random(519).shuffle(rows)

    times, per_job, texts = [], [], []
    tp = fp = fn = lvl_ok = lvl_n = 0
    yrs_ok = yrs_n = sen_ok = sen_n = skipped = yrs_found = 0
    for jid, title, desc, req, pref, yrs, sen, stored in rows:
        if len(per_job) >= args.n:
            break
        text = text_from_columns(title, desc, req, pref)
        t = time.perf_counter()
        try:
            r = parse_jd(text, labeler, tax, analyzer)
        except JdError:
            skipped += 1
            continue
        ms = (time.perf_counter() - t) * 1000
        times.append(ms)
        texts.append(text)
        want = dict(x.split(":", 1) for x in stored)
        got = {s["skill_id"]: s["level"] for s in r["skills"]}
        tp += len(want.keys() & got.keys())
        fp += len(got.keys() - want.keys())
        fn += len(want.keys() - got.keys())
        for k in want.keys() & got.keys():
            lvl_n += 1
            lvl_ok += want[k] == got[k]
        if yrs is not None:  # số đã lưu lấy từ ô có cấu trúc của nguồn (VietnamWorks 3,1 / 0,8…),
            yrs_n += 1  # không phải từ văn bản: chỉ để tham khảo, kiểm tay ở report
            yrs_ok += r["years_exp_min"] is not None and abs(r["years_exp_min"] - float(yrs)) < 0.01
        yrs_found += r["years_exp_min"] is not None
        if sen and sen != "unknown":
            sen_n += 1
            sen_ok += r["seniority"] == sen
        per_job.append({"job_id": jid, "ms": round(ms, 1), "n_skills": len(got),
                        "n_stored": len(want), "years": r["years_exp_min"],
                        "seniority": r["seniority"], "method": r["seniority_method"],
                        "warnings": [w["code"] for w in r["warnings"]]})  # fmt: skip

    file_times = []
    for text in texts[:5]:
        for kind, data in (("docx", _docx(text)), ("pdf", _pdf(text))):
            if data is None:
                continue
            t = time.perf_counter()
            try:
                r = parse_jd(file_text(data, f"jd.{kind}"), labeler, tax, analyzer)
                ok = True
            except Exception:  # noqa: BLE001
                ok = False
            file_times.append({"kind": kind, "ms": round((time.perf_counter() - t) * 1000, 1),
                               "ok": ok, "kb": round(len(data) / 1024, 1),
                               "n_skills": len(r["skills"]) if ok else 0})  # fmt: skip

    prec = tp / (tp + fp) if tp + fp else 0
    rec = tp / (tp + fn) if tp + fn else 0
    fms = [f["ms"] for f in file_times]
    summary = {
        "n": len(times), "skipped_short": skipped, "load_s": round(t_load, 2),
        "text_ms": {"p50": round(statistics.median(times), 1), "p95": round(pct(times, 0.95), 1),
                    "max": round(max(times), 1)},
        "file_ms": {"p50": round(statistics.median(fms), 1), "max": round(max(fms), 1),
                    "n": len(fms), "ok": sum(f["ok"] for f in file_times)} if fms else None,
        "skills_vs_stored": {"precision": round(prec, 3), "recall": round(rec, 3),
                             "level_agree": round(lvl_ok / lvl_n, 3) if lvl_n else None},
        "years_found": f"{yrs_found}/{len(times)}", "years_agree_stored": f"{yrs_ok}/{yrs_n}",
        "seniority_agree": f"{sen_ok}/{sen_n}",
        "no_skills": sum("no_skills" in j["warnings"] for j in per_job),
        "seniority_methods": {m: sum(j["method"] == m for j in per_job)
                              for m in ("title", "jd_level", "years", "none")},
    }  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "bench.json").write_text(
        json.dumps({"summary": summary, "jobs": per_job, "files": file_times}, indent=1),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
