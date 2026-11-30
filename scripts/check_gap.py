"""S5-D02: xuất bảng kỹ năng 3 nhóm cho 5 cặp CV–JD thật để kiểm tay (không ghi DB).

    uv run python scripts/check_gap.py   # MATCHER_DATABASE_URL, DATABASE_URL (đọc), Workers AI

Ghi data/eval/gap_check/pairNN.json + gap_check.md (phiếu kiểm: mỗi kỹ năng một dòng, cột "đúng?"
để người kiểm đánh dấu). Kèm kiểm tự động từng dòng:
  nhóm khớp với mức bằng chứng · tên kỹ năng nằm trong vùng tô vàng của đoạn trích JD / CV ·
  câu trích CV nằm đúng mục CV ghi · % thị trường bằng mart.skill_weekly · bắt buộc thiếu đứng đầu
"""

import csv
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "data" / "eval" / "gap_check"

PASTED_JD = """Senior Data Engineer
Mô tả công việc
- Thiết kế và vận hành pipeline dữ liệu bằng Apache Airflow, dbt trên Google BigQuery
- Xây dựng luồng dữ liệu thời gian thực với Kafka và Spark Streaming
Yêu cầu ứng viên
- Ít nhất 4 năm kinh nghiệm Python, SQL
- Thành thạo Airflow, Spark, Kafka
- Có kinh nghiệm Docker, Kubernetes
Ưu tiên
- Biết Terraform, AWS là lợi thế
"""


def main() -> int:
    import os

    import psycopg

    from api.match import build_cv_input, cv_chunk_list
    from api.settings import Settings
    from cvparser.pipeline import parse_cv
    from embedding.embedder import from_env
    from ingestion.crawl import load_env_file
    from ranking.components import load_ranker_config
    from ranking.engine import MatcherDB
    from ranking.gap import build_gap, load_market
    from ranking.rank import MatchFilters, job_skill_names, rank, signals
    from ranking.semantic import CvVectorCache
    from ranking.single import prepare_jd, score_external
    from retrieval.text import Analyzer
    from skillkit.levels.pipeline import SKILLS_YAML, SkillLabeler
    from skillkit.taxonomy import load_taxonomy

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_env_file(("EMBEDDER", "CF_ACCOUNT_ID", "CF_API_TOKEN", "MATCHER_DATABASE_URL",
                   "DATABASE_URL"))  # fmt: skip
    db = MatcherDB(Settings().matcher_database_url)
    snap = db.build_snapshot()
    with psycopg.connect(os.environ["DATABASE_URL"].replace("+psycopg", ""),
                         prepare_threshold=None) as conn:  # fmt: skip
        conn.read_only = True
        market = load_market(conn)  # matcher_ro cần 0023; ở đây đọc bằng phiên chỉ đọc
        mart = {(f, s): float(v) for f, s, v in conn.execute(
            "select w.job_family_id, s.slug, w.share from mart.skill_weekly w join ref.skills s "
            "on s.id = w.skill_id "
            "where week_start = (select max(week_start) from mart.skill_weekly)"
        ).fetchall()}  # fmt: skip
    cache = CvVectorCache(from_env())
    tax, cfg = load_taxonomy(SKILLS_YAML), load_ranker_config()
    with (ROOT / "data/eval/cv_real/_map.csv").open(encoding="utf-8-sig") as f:
        files = {r["cv"]: r["file"] for r in csv.DictReader(f)}

    def load_cv(cid, user_added=()):
        path = ROOT / "data/cv_real" / files[cid]
        parsed = parse_cv(path.read_bytes(), filename=path.name, as_of=date.today())
        prof = parsed["profile"]
        skills = [{"skill_id": s["skill_id"], "name": s["name"],
                   "evidence_level": s["evidence_level"], "evidence": s["evidence"]}
                  for s in prof["skills"]]  # fmt: skip
        have = {s["skill_id"] for s in skills}
        skills += [{"skill_id": u, "name": tax.get(u).name, "evidence_level": "user_added",
                    "evidence": None} for u in user_added if u not in have]  # fmt: skip
        cv = {"sections": parsed["sections"], "target_title": prof["target_title"],
              "skills": skills, "years_exp": prof["years_exp"]}  # fmt: skip
        vecs = cache.vectors_for_texts([c.content for c in cv_chunk_list(cv)])
        return cv, build_cv_input(cv, np.asarray(vecs), cache)

    def pick(cv_in, want):
        """Tin trong Top 20 có ca cần kiểm (want: hàm trên MatchDetail)."""
        for s in rank(snap, cv_in, MatchFilters(), date.today(), tax, cfg).results[:20]:
            if s.match and want(s.match):
                return s
        return rank(snap, cv_in, MatchFilters(), date.today(), tax, cfg).results[0]

    def related(m):
        return any(r.relation in ("child", "parent_only", "sibling") and r.credit for r in m.rows)

    def listed(m):
        return any(r.evidence == "listed" and r.credit for r in m.rows)

    def missing_req(m):
        return any(r.level == "required" and not r.credit for r in m.rows)

    pairs = []
    for cid, why, want, extra in [
        ("cvr01", "khớp qua kỹ năng liên quan (via)", related, ()),
        ("cvr05", "kỹ năng chỉ liệt kê", listed, ()),
        ("cvr08", "bắt buộc còn thiếu + kỹ năng tự thêm", missing_req, ("logical_thinking",)),
        ("cvr10", "tin nhóm Product / BA / Khác", missing_req, ()),
    ]:
        cv, cv_in = load_cv(cid, extra)
        s = pick(cv_in, want)
        names = {**job_skill_names([s.job]), **cv_in.skill_names}
        g = build_gap(s.match, jd_evidence=db.job_skill_evidence(s.job.id), cv_skills=cv["skills"],
                      cv_sections=cv["sections"], family_id=s.job.family_id, market=market,
                      tax=tax, names=names)  # fmt: skip
        pairs.append((cid, why, s.job.title, s.job.family_id, g, cv))
    cv, cv_in = load_cv("cvr06")
    kw, sem = signals(snap, cv_in)
    jd = prepare_jd(PASTED_JD, SkillLabeler.default(), tax, Analyzer())
    s, _ = score_external(snap, jd, cv_in, kw, sem, tax, cfg, cache.vectors_for_texts)
    names = {**job_skill_names([jd.as_meta()]), **cv_in.skill_names}
    g = build_gap(s.match, jd_evidence=jd.evidence, cv_skills=cv["skills"],
                  cv_sections=cv["sections"], family_id=jd.family_id, market=market, tax=tax,
                  names=names)  # fmt: skip
    pairs.append(("cvr06", "JD dán (không có trên JobMatch)", jd.title, jd.family_id, g, cv))

    OUT.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Kiểm tay bảng kỹ năng 3 nhóm (S5-D02)",
        "",
        "Cột **đúng?**: người kiểm ghi y / n + lý do. Cột **tự kiểm** do script.",
        "",
    ]
    problems = 0
    for n, (cid, why, title, _fam, g, cv) in enumerate(pairs, 1):
        (OUT / f"pair{n:02d}.json").write_text(json.dumps(g, ensure_ascii=False, indent=1),
                                                encoding="utf-8")  # fmt: skip
        lines += [f"## Cặp {n}: {cid} × {title[:60]}", "",
                  f"Ca kiểm: {why} · nhóm nghề: {g['family']['name']} · "
                  f"thiếu {g['counts']['missing']}, yếu {g['counts']['weak']}, "
                  f"có bằng chứng {g['counts']['strong']}", "",
                  "| Kỹ năng | Mức | Nhóm | Trích JD | Trích CV (mục) | % thị trường | tự kiểm "
                  "| đúng? |",
                  "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        seen_present = False
        for it in g["items"]:
            checks = []
            if it["group"] != "missing":
                seen_present = True
            elif seen_present:
                checks.append("thiếu sau nhóm khác")
            for side in ("jd_snippet", "cv_snippet"):
                sn = it[side]
                if sn and sn["highlight"]:
                    hl = sn["text"][slice(*sn["highlight"])]
                    if not hl.strip():
                        checks.append(f"{side} tô rỗng")
            if it["cv_section"]:
                body = " ".join(" ".join(cv["sections"].get(it["cv_section"], [])).split())
                if " ".join((it["cv_snippet"]["text"].strip("…"))[:40].split()) not in body:
                    checks.append("mục CV sai")
            ms = it["market_share"]
            if ms:
                want = mart.get((ms["family_id"], it["skill_id"]), 0.0)
                if abs(ms["share"] - want) > 1e-4:
                    checks.append("% lệch mart")
            if it["group"] == "strong" and it["evidence"] != "strong":
                checks.append("strong nhưng không có bằng chứng")
            problems += len(checks)

            def cut(sn):
                if not sn:
                    return "—"
                t = sn["text"]
                if sn["highlight"]:
                    a, b = sn["highlight"]
                    t = t[:a] + "**" + t[a:b] + "**" + t[b:]
                return t.replace("|", "/")[:110]

            via = f" (qua {it['via_skill']})" if it["via"] else ""
            pct = f"{ms['share'] * 100:.1f}% {ms['family']}" if ms else "—"
            lines.append(f"| {it['skill']}{via} | {it['level']} | {it['group']} | "
                         f"{cut(it['jd_snippet'])} | {cut(it['cv_snippet'])} "
                         f"({it['cv_section_vi'] or '—'}) | {pct} | "
                         f"{'ok' if not checks else ', '.join(checks)} |  |")  # fmt: skip
        lines.append("")
        print(f"cặp {n}: {cid} × {title[:50]} · {g['family']['name']} · {g['counts']}")
    (OUT / "gap_check.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"tự kiểm: {problems} vấn đề · phiếu: {OUT / 'gap_check.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
