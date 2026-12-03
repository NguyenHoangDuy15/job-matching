"""S5-D04: kiểm AC "JD lạ vẫn ra ≥ 3 kỹ năng hợp lệ" bằng Gemini thật (không ghi DB).

    uv run python scripts/check_tier3.py [--n 30]   # MATCHER_DATABASE_URL + LLM_API_KEY (.env)

Tập kiểm:
  A. N tin crawl đang mở mà Tầng 1+2 (đã lưu core.job_skills) bắt < 3 kỹ năng bắt buộc/ưu tiên
     (seed 524), ghép lại văn bản JD có tiêu đề mục.
  B. 5 JD tự viết dùng cách gọi lạ (từ điển không bắt được).
Mỗi JD: phễu 3 tầng (chế độ api: gemini-3.5-flash-lite, hết giờ 6 giây). Cache lưu ở file
data/eval/tier3/cache.json (thay ops.llm_cache để không ghi DB production) → chạy lần 2 phải trúng
cache 100%, 0 lượt gọi. Ghi data/eval/tier3/check.md (phiếu kiểm tay từng kỹ năng LLM thêm) và
summary.json (số liệu, chi phí ước tính).
"""

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "data" / "eval" / "tier3"

ODD = [
    (
        "Kỹ sư hệ thống phân tán",
        """Kỹ sư hệ thống phân tán
Mô tả công việc
- Viết dịch vụ phụ trợ bằng ngôn ngữ của Google, quen goroutine và channel.
- Các dịch vụ gọi nhau qua Protocol Buffers trên HTTP/2.
Yêu cầu ứng viên
- Có kinh nghiệm cơ sở dữ liệu quan hệ mã nguồn mở hình con voi, tối ưu index.
- Tư duy hệ thống, chủ động trong công việc.
Ưu tiên
- Từng mô tả hạ tầng bằng HCL của HashiCorp là lợi thế.""",
    ),
    (
        "Lập trình viên giao diện",
        """Lập trình viên giao diện web
Mô tả công việc
- Xây dựng màn hình bằng thư viện component của Meta, quản lý state bằng hook.
- Viết kiểu bằng utility-first CSS, đóng gói bằng Vite.
Yêu cầu ứng viên
- Thành thạo TS (kiểu tĩnh cho JS), hiểu DOM và sự kiện trình duyệt.
- Biết gọi REST, xử lý JSON.
Ưu tiên
- Từng viết test end-to-end bằng công cụ của Microsoft chạy nhiều trình duyệt là lợi thế.""",
    ),
    (
        "Chuyên viên dữ liệu",
        """Chuyên viên phân tích số liệu kinh doanh
Mô tả công việc
- Viết truy vấn trên kho dữ liệu cột của Google, dựng báo cáo trên công cụ trực quan của Microsoft.
- Làm sạch dữ liệu bằng thư viện DataFrame của Python.
Yêu cầu ứng viên
- Hiểu thống kê mô tả, kiểm định A/B.
- Thành thạo bảng tính, hàm VLOOKUP, pivot.
Ưu tiên
- Biết điều phối pipeline bằng DAG của Apache là lợi thế.""",
    ),
    (
        "Kỹ sư vận hành đám mây",
        """Kỹ sư vận hành đám mây
Mô tả công việc
- Vận hành cụm điều phối container mã nguồn mở do Google khởi xướng,
  viết chart cho trình quản lý gói của nó.
- Theo dõi hệ thống bằng bộ thu thập metric kéo (pull) và bảng điều khiển đồ thị.
Yêu cầu ứng viên
- Kinh nghiệm với dịch vụ đám mây của Amazon (máy ảo, lưu trữ đối tượng).
- Viết pipeline CI trên nền tảng quản lý mã của Microsoft.
Ưu tiên
- Có chứng chỉ quản trị viên cụm là lợi thế.""",
    ),
    (
        "Kiểm thử viên",
        """Kiểm thử viên phần mềm
Mô tả công việc
- Viết kịch bản kiểm thử tự động giao diện web bằng bộ điều khiển trình duyệt lâu đời nhất.
- Gọi thử API bằng ứng dụng hình người đưa thư màu cam.
Yêu cầu ứng viên
- Quản lý lỗi trên phần mềm theo dõi công việc của Atlassian.
- Hiểu quy trình làm việc theo sprint.
Ưu tiên
- Biết kiểm thử hiệu năng bằng công cụ của Apache là lợi thế.""",
    ),
]

_SQL = """
select j.id, j.title, j.description, j.requirements, j.preferred
  from core.jobs j
 where j.origin = 'crawled' and j.status = 'open'
   and coalesce(j.description, '') || coalesce(j.requirements, '') <> ''
   and (select count(*) from core.job_skills s
         where s.job_id = j.id and s.level in ('required', 'preferred')) < 3
"""


class FileStore:
    """ops.llm_cache thay bằng file (không ghi DB production); chi phí giữ trong RAM."""

    def __init__(self, path: Path):
        self.path = path
        self.cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.rows: list[tuple] = []

    def get(self, key, model):
        return self.cache.get(f"{key.hex()}|{model}")

    def put(self, key, model, items):
        self.cache[f"{key.hex()}|{model}"] = items
        self.path.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")

    def usage(self, model, tokens_in, tokens_out, cost, hit, latency_ms=None):
        self.rows.append((model, tokens_in, tokens_out, cost, hit))


def main() -> int:
    import dataclasses

    from api.settings import Settings
    from ingestion.crawl import load_env_file
    from ranking.engine import MatcherDB
    from ranking.jd_parse import parse_jd
    from ranking.single import JdError, text_from_columns
    from retrieval.text import Analyzer
    from skillkit.levels.pipeline import SkillLabeler
    from skillkit.llm.gateway import GeminiClient, Tier3, load_llm_config

    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_env_file(("MATCHER_DATABASE_URL", "LLM_API_KEY"))
    settings = Settings()
    if not settings.llm_api_key:
        print("thiếu LLM_API_KEY trong .env")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_llm_config()
    store = FileStore(OUT / "cache.json")
    base = SkillLabeler.default()
    tax, analyzer = base.taxonomy, Analyzer()
    tier3 = Tier3(GeminiClient(settings.llm_api_key, cfg.endpoint), store, tax, cfg.api, cfg)
    lab = dataclasses.replace(base, tier3=tier3)

    db = MatcherDB(settings.matcher_database_url)
    with db.connect() as conn:
        rows = conn.execute(_SQL).fetchall()
    random.Random(524).shuffle(rows)
    cases = [("A", r[0], r[1], text_from_columns(r[1], r[2], r[3], r[4])) for r in rows]
    cases = cases[: args.n] + [("B", None, t, body) for t, body in ODD]

    results, lines = [], ["# Kiểm tay Tầng 3 (S5-D04)", "",
                          "Cột **đúng?**: người kiểm ghi y / n. LLM chỉ được thêm kỹ năng có "
                          "câu trích nguyên văn trong JD.", ""]  # fmt: skip
    for kind, jid, title, text in cases:
        t0 = time.perf_counter()
        try:
            before = parse_jd(text, base, tax, analyzer)
            r = parse_jd(text, lab, tax, analyzer)
            if (
                r["llm"].get("status") == "unavailable"
            ):  # 429 / 503 gói miễn phí: chờ, thử lại 1 lần
                time.sleep(15)
                r = parse_jd(text, lab, tax, analyzer)
        except JdError:
            continue
        ms = (time.perf_counter() - t0) * 1000
        n0, n1 = len(before["skills"]), len(r["skills"])
        added = [s for s in r["skills"] if s["extractor"] == "llm"]
        status = r["llm"].get("status")
        results.append({"kind": kind, "job_id": jid, "before": n0, "after": n1,
                        "added": len(added), "status": status, "ms": round(ms)})  # fmt: skip
        lines += [f"## {kind} · {jid or '-'} · {title[:70]}", "",
                  f"Tầng 1+2: {n0} kỹ năng → sau Tầng 3: {n1} ({status})", ""]  # fmt: skip
        if added:
            lines += ["| Kỹ năng LLM thêm | Mức | Câu trích JD | đúng? |", "|---|---|---|---|"]
            for s in added:
                ev = (s["evidence"] or {}).get("text", "").replace("|", "/")[:120]
                lines.append(f"| {s['name']} (`{s['skill_id']}`) | {s['level']} | {ev} |  |")
            lines.append("")
        print(f"{kind} {jid or '-':>5} {n0} → {n1} {r['llm'].get('status'):12} {ms:6.0f} ms  "
              f"{title[:50]}")  # fmt: skip

    called = [u for u in store.rows if not u[4]]
    hits = [u for u in store.rows if u[4]]
    need = [x for x in results if x["before"] < cfg.min_skills]
    ok = [x for x in need if x["after"] >= cfg.min_skills]
    llm_ms = [x["ms"] for x in results if x["status"] in ("called", "cache")]
    summary = {
        "jd": len(results), "need_tier3": len(need), "after_ge3": len(ok),
        "after_ge3_by_kind": {k: f"{sum(1 for x in ok if x['kind'] == k)}/"
                                 f"{sum(1 for x in need if x['kind'] == k)}" for k in "AB"},
        "added_total": sum(x["added"] for x in results),
        "status": {s: sum(1 for x in results if x["status"] == s)
                   for s in ("called", "cache", "unavailable", "over_budget", "not_needed")},
        "calls": len(called), "cache_hits": len(hits),
        "tokens_in": sum(u[1] for u in called), "tokens_out": sum(u[2] for u in called),
        "cost_usd_est": round(sum(u[3] for u in called), 4),
        "ms": {"p50": statistics.median(llm_ms), "max": max(llm_ms)} if llm_ms else None,
    }  # fmt: skip
    (OUT / "check.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT / "summary.json").write_text(json.dumps({"summary": summary, "jobs": results}, indent=1),
                                      encoding="utf-8")  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
