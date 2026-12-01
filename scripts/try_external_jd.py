"""S5-D06: thử 10 JD từ trang KHÔNG crawl (TopDev, CareerViet, Glints, JobsGO, 123job,
Workable) với CV của nhóm, đúng đường của POST /match/single-jd khi dán / tải file (không ghi DB).

    uv run python scripts/try_external_jd.py   # MATCHER_DATABASE_URL, Workers AI, LLM_API_KEY

JD: data/eval/jd_external/caseNN.txt (không lên git). Ca 07 đi đường tải file (PDF dựng từ văn
bản), ca 06 là HTML + emoji như khi copy cả khối trang web. Ghi cases.md (phiếu kiểm tay) và
cases.json (số liệu). Tầng 3 dùng cache file thay ops.llm_cache.
"""

import csv
import io
import json
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
DIR = ROOT / "data" / "eval" / "jd_external"
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"

CASES = [  # (ca, CV, nguồn, điều cần thử)
    ("01", "cvr01", "TopDev", "JD tiếng Anh chuẩn, CV hợp vai trò"),
    ("02", "cvr02", "TopDev", "Tiếng Anh, Required / Desirable Qualifications, gạch đầu dòng •"),
    ("03", "cvr05", "CareerViet", "Khoảng năm 5–8, nhiều công cụ DevOps"),
    ("04", "cvr06", "Glints", "Đoạn giới thiệu dự án trước gạch đầu dòng, SQL/ETL"),
    ("05", "cvr07", "JobsGO", "JD AI/LLM, kỹ năng mới (RAG, LangChain, vector DB)"),
    ("06", "cvr08", "123job", "Dán nguyên khối HTML + emoji"),
    ("07", "cvr03", "JobsGO", "Tải file PDF"),
    ("08", "cvr09", "Workable", "Tiếng Anh, DevOps nhưng CV bảo mật (hợp một phần)"),
    ("09", "cvr10", "Glints", "Không hợp vai trò: JD Mobile, CV BA/PO"),
    ("10", "cvr04", "JobsGO", "JD không phải IT (kế toán)"),
]


def _pdf(text: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(TTFont("VN", FONT))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for line in text.splitlines():
        c.setFont("VN", 10)
        c.drawString(40, y, line[:100])
        y -= 14
    c.save()
    return buf.getvalue()


def main() -> int:
    import dataclasses

    from check_tier3 import FileStore

    from api.jd_input import file_text
    from api.match import build_cv_input, cv_chunk_list
    from api.settings import Settings
    from cvparser.pipeline import parse_cv
    from embedding.embedder import from_env
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.gap import build_gap
    from ranking.rank import job_skill_names, signals
    from ranking.semantic import CvVectorCache
    from ranking.single import prepare_jd, score_external, warnings_for
    from retrieval.text import Analyzer
    from skillkit.levels.pipeline import SkillLabeler
    from skillkit.llm.gateway import GeminiClient, Tier3, load_llm_config

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_env_file(("EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN", "MATCHER_DATABASE_URL",
                   "LLM_API_KEY"))  # fmt: skip
    settings = Settings()
    db = MatcherDB(settings.matcher_database_url)
    t = time.perf_counter()
    snap = db.build_snapshot()
    print(f"kho {snap.corpus_size} tin ({time.perf_counter() - t:.0f} s)")
    cache = CvVectorCache(from_env())
    cfg = load_ranker_config()
    base = SkillLabeler.default()
    tax, an = base.taxonomy, Analyzer()
    lcfg = load_llm_config()
    lab = base
    if settings.llm_api_key:
        lab = dataclasses.replace(base, tier3=Tier3(
            GeminiClient(settings.llm_api_key, lcfg.endpoint),
            FileStore(DIR / "llm_cache.json"), tax, lcfg.api, lcfg))  # fmt: skip
    with (ROOT / "data/eval/cv_real/_map.csv").open(encoding="utf-8-sig") as f:
        files = {r["cv"]: r["file"] for r in csv.DictReader(f)}

    def load_cv(cid):
        path = ROOT / "data/cv_real" / files[cid]
        parsed = parse_cv(path.read_bytes(), filename=path.name, as_of=date.today())
        prof = parsed["profile"]
        skills = [{"skill_id": s["skill_id"], "name": s["name"],
                   "evidence_level": s["evidence_level"], "evidence": s["evidence"]}
                  for s in prof["skills"]]  # fmt: skip
        cv = {"sections": parsed["sections"], "target_title": prof["target_title"],
              "skills": skills, "years_exp": prof["years_exp"]}  # fmt: skip
        vecs = cache.vectors_for_texts([c.content for c in cv_chunk_list(cv)])
        return cv, build_cv_input(cv, np.asarray(vecs), cache)

    out, lines = [], ["# S5-D06 · 10 JD ngoài kho × CV của nhóm", "",
                      "Cột **đúng?** cho người kiểm. Số liệu: cases.json.", ""]  # fmt: skip
    for case, cid, src, why in CASES:
        raw = (DIR / f"case{case}.txt").read_text(encoding="utf-8")
        cv, cv_in = load_cv(cid)
        t0 = time.perf_counter()
        if case == "07":
            raw_text = file_text(_pdf(raw), "jd.pdf")
            path = "file PDF"
        else:
            raw_text, path = raw, "dán"
        kw, sem = signals(snap, cv_in)
        jd = prepare_jd(raw_text, lab, tax, an)
        s, _ = score_external(snap, jd, cv_in, kw, sem, tax, cfg, cache.vectors_for_texts)
        names = {**job_skill_names([jd.as_meta()]), **cv_in.skill_names}
        g = build_gap(s.match if s else None, jd_evidence=jd.evidence, cv_skills=cv["skills"],
                      cv_sections=cv["sections"], family_id=jd.family_id, market=snap.market,
                      tax=tax, names=names)  # fmt: skip
        warns = [w["code"] for w in warnings_for(jd, s, True)]
        ms = (time.perf_counter() - t0) * 1000
        llm = {r.skill_id for r in jd.labels if r.source == "llm"}
        req = [n + ("*" if sl in llm else "") for sl, n, lv in jd.skills if lv == "required"]
        pref = [n + ("*" if sl in llm else "") for sl, n, lv in jd.skills if lv == "preferred"]
        comps = s.combined.components if s else {}
        row = {"case": case, "cv": cid, "source": src, "path": path, "why": why,
               "title": jd.title, "sections": jd.section_method,
               "required": req, "preferred": pref, "years": jd.years_exp_min,
               "seniority": jd.seniority, "family": g["family"]["name"],
               "llm": jd.llm.get("status"), "score": s.combined.h if s else None,
               "components": {k: (round(v, 3) if v is not None else None)
                              for k, v in comps.items()},
               "warnings": warns, "gap": g["counts"],
               "missing_required": [i["skill"] for i in g["items"]
                                    if i["group"] == "missing" and i["level"] == "required"],
               "ms": round(ms)}  # fmt: skip
        out.append(row)
        lines += [f"## Ca {case} · {src} · {jd.title[:70]} × {cid}", "",
                  f"Thử: {why} · đường: {path} · tách mục: {jd.section_method} · "
                  f"nhóm nghề: {row['family']} · Tầng 3: {row['llm']}", "",
                  f"- Bắt buộc ({len(req)}): {', '.join(req) or '—'}",
                  f"- Ưu tiên ({len(pref)}): {', '.join(pref) or '—'}",
                  f"- Số năm: {jd.years_exp_min} · cấp bậc: {jd.seniority}",
                  f"- Điểm **{row['score']}** · K/M/E/X {row['components']}",
                  f"- Cảnh báo: {', '.join(warns) or '—'}",
                  f"- Bảng kỹ năng: {g['counts']} · bắt buộc còn thiếu: "
                  f"{', '.join(row['missing_required']) or '—'}",
                  f"- Thời gian: {row['ms']} ms", "", "đúng? / ghi chú:", ""]  # fmt: skip
        print(f"{case} {cid} {src:10} {str(row['score']):>5} req {len(req):2} pref "
              f"{len(pref):2} {jd.section_method:9} {row['llm']:10} {row['ms']:5} ms "
              f"{','.join(warns)}")  # fmt: skip
    (DIR / "cases.md").write_text("\n".join(lines), encoding="utf-8")
    (DIR / "cases.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                    encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
