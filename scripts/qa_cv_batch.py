"""S6-D06 (US-24): kiểm thử lô 50 CV ẩn danh qua worker THẬT — thời gian, file lỗi, PII, kỹ năng.

    uv run python scripts/make_cv_batch.py          # sinh lô (một lần)
    uv run python scripts/qa_cv_batch.py --workers 2 --runs 3

Worker thật (`CvBatchWorker` + `ParsePool` có timeout cứng + Workers AI bge-m3), hàng đợi / DB /
Storage giả trong RAM (không ghi Supabase). Đo từ lúc worker khởi động (gồm nạp mô hình) tới khi
cả 50 CV có trạng thái cuối — đúng định nghĩa AC "50 CV ≤ 60 giây" (không tính thời gian HR tải
file lên). Kiểm:
  1. 47 CV tốt `parsed`; 3 file lỗi cố ý `failed` đúng mã (ocr_required, encrypted, corrupt_file).
  2. KHÔNG còn PII giả (họ tên, email, SĐT, ngày sinh, địa chỉ, LinkedIn) trong mọi thứ được lưu
     hoặc gửi ra ngoài: text_redacted, sections, profile, và nội dung các đoạn gửi Workers AI.
  3. Bắt kỹ năng chính của CV, số năm kinh nghiệm hợp lý.
In số tổng hợp, không in nội dung CV. Kết quả JSON: data/qa/cv_batch_50_result.json.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

BATCH = ROOT / "data" / "qa" / "cv_batch_50"
RESULT = ROOT / "data" / "qa" / "cv_batch_50_result.json"
ORG = "b0000000-0000-0000-0000-0000000000aa"
LIMIT_S = 60.0


def fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("Đ", "D").replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def pii_leaks(pii: dict, blob: str) -> list[str]:
    """Loại PII giả còn xuất hiện trong `blob` (so cả có dấu, không dấu, SĐT bỏ khoảng trắng)."""
    low, flat = blob.lower(), fold(blob)
    digits = re.sub(r"\D", "", blob)
    out = []
    if pii["name"].lower() in low or fold(pii["name"]) in flat:
        out.append("name")
    for k in ("email", "linkedin", "dob"):
        if pii[k].lower() in low:
            out.append(k)
    if re.sub(r"\D", "", pii["phone"]) in digits:
        out.append("phone")
    m = re.search(r"ngõ \d+", pii["address"])
    if m and m.group(0) in low:
        out.append("address")
    return out


class CaptureStore:
    """pgmq + app.cvs trong RAM, giữ lại những gì worker GHI (để kiểm PII) và mã lỗi."""

    def __init__(self, files):
        from batch.cv_worker import CvRecord, QueueMessage

        self.records, self.queue, self.result = {}, [], {}
        for i, (cv_id, data, name) in enumerate(files, 1):
            import hashlib

            sha = hashlib.sha256(data).hexdigest()
            ext = Path(name).suffix
            self.records[cv_id] = CvRecord(cv_id, ORG, 1, None, f"o/{ORG}/1/{cv_id}{ext}", sha,
                                           "queued")  # fmt: skip
            self.queue.append(QueueMessage(i, 1, {"cv_id": cv_id, "file_sha256": sha}))

    def read_messages(self, queue_name, vt_seconds, batch_size):
        out, self.queue = self.queue[:batch_size], self.queue[batch_size:]
        return out

    def load_cv(self, cv_id):
        return self.records.get(cv_id)

    def mark_parsing(self, cv_id):
        pass

    def mark_queued(self, cv_id):
        self.result[cv_id] = {"status": "retry"}

    def delete_message(self, queue_name, msg_id):
        pass

    def commit_parsed(self, *, cv_id, parsed, chunks, vectors, **kw):
        assert len(chunks) == len(vectors)
        self.result[cv_id] = {
            "status": "parsed",
            "parsed": parsed,
            "chunks": [c.content for c in chunks],
            "t": time.perf_counter(),
        }
        return len(parsed["profile"].get("skills") or [])

    def commit_failed(self, *, cv_id, error_code, **kw):
        self.result[cv_id] = {"status": "failed", "error": error_code, "t": time.perf_counter()}


class FileStorage:
    def __init__(self, files):
        self.by_path = {f"o/{ORG}/1/{cv_id}{Path(n).suffix}": d for cv_id, d, n in files}

    def download(self, path):
        return self.by_path[path]


def run_once(
    manifest: dict, workers: int, batch_size: int, timeout: float, pipeline: bool = True
) -> dict:
    from api.worker import ParsePool
    from batch.cv_worker import CvBatchWorker, WorkerConfig
    from embedding.embedder import from_env

    files = [(f"00000000-0000-0000-0000-{i + 1:012d}", (BATCH / f["file"]).read_bytes(), f["file"])
             for i, f in enumerate(manifest["files"])]  # fmt: skip
    embedder = from_env()
    t0 = time.perf_counter()
    pool = ParsePool(workers, timeout)
    warm_ok = pool.warm()
    warm_s = time.perf_counter() - t0
    store = CaptureStore(files)
    try:
        worker = CvBatchWorker(store, FileStorage(files), embedder,
                               config=WorkerConfig(batch_size=batch_size, workers=workers,
                                                   pipeline=pipeline),
                               parse_fn=pool.run)  # fmt: skip
        summary = worker.run_until_empty()
    finally:
        pool.close()
    total_s = time.perf_counter() - t0
    checks = []
    for (cv_id, _, name), f in zip(files, manifest["files"], strict=True):
        r = store.result.get(cv_id, {"status": "missing"})
        c = {"file": name, "expect": f["expect"], "status": r["status"]}
        if f["expect"] == "failed":
            c["ok"] = r["status"] == "failed" and r.get("error") == f["error"]
            c["error"], c["want_error"] = r.get("error"), f["error"]
        else:
            ok = r["status"] == "parsed"
            if ok:
                p = r["parsed"]
                blob = json.dumps({"t": p["text_redacted"], "s": p["sections"], "p": p["profile"],
                                   "c": r["chunks"]}, ensure_ascii=False)  # fmt: skip
                c["leaks"] = pii_leaks(f["pii"], blob)
                got = {fold(s.get("name") or s["skill_id"]) for s in p["profile"]["skills"]}
                want = [fold(s) for s in f["skills"]]
                hit = [w for w in want if any(w in g or g in w for g in got)]
                c["skill_recall"] = round(len(hit) / len(want), 2)
                ye = p["profile"].get("years_exp")
                c["years_ok"] = (ye is None and f["years"] == 0) or (
                    ye is not None and abs(float(ye) - f["years"]) <= 1.0)  # fmt: skip
                c["done_s"] = round(r["t"] - t0, 1)
                ok = not c["leaks"]
            c["ok"] = ok
        checks.append(c)
    good = [c for c in checks if c["expect"] == "parsed"]
    done = sorted(c["done_s"] for c in good if "done_s" in c)
    stages = {k[:-3]: round(v / 1000, 1) for k, v in summary.stats.items() if k.endswith("_ms")}
    p95 = done[min(len(done) - 1, round(0.95 * (len(done) - 1)))] if done else None
    return {
        "workers": workers, "batch_size": batch_size, "pipeline": pipeline, "warm_ok": warm_ok,
        "warm_s": round(warm_s, 1), "total_s": round(total_s, 1), "ac_60s": total_s <= LIMIT_S,
        "stages_s": stages,
        "embed_calls": int(summary.stats.get("embed_calls", 0)),
        "chunks": int(summary.stats.get("chunks", 0)),
        "parsed": sum(c["status"] == "parsed" for c in checks),
        "failed_as_expected": sum(c["ok"] for c in checks if c["expect"] == "failed"),
        "pii_leaks": {c["file"]: c["leaks"] for c in good if c.get("leaks")},
        "skill_recall_mean": round(statistics.mean(c["skill_recall"] for c in good
                                                   if "skill_recall" in c), 3),
        "years_ok": sum(bool(c.get("years_ok")) for c in good),
        "done_p50_p95_s": [done[len(done) // 2], p95] if done else None,
        "all_ok": all(c["ok"] for c in checks),
        "checks": checks,
    }  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--batch-size", type=int, default=10)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--no-pipeline", action="store_true", help="tắt chạy chồng (S6-D06) để so")
    args = ap.parse_args(argv)
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    manifest = json.loads((BATCH / "manifest.json").read_text(encoding="utf-8"))
    runs = []
    for k in range(args.runs):
        r = run_once(manifest, args.workers, args.batch_size, args.timeout, not args.no_pipeline)
        runs.append(r)
        print(json.dumps({key: v for key, v in r.items() if key != "checks"}, ensure_ascii=False),
              flush=True)  # fmt: skip
        bad = [c for c in r["checks"] if not c["ok"]]
        if bad:
            print(
                f"  lượt {k + 1}: {len(bad)} file không đạt: "
                f"{[(c['file'], c['status'], c.get('error'), c.get('leaks')) for c in bad]}"
            )
    RESULT.write_text(json.dumps(runs, ensure_ascii=False, indent=1), encoding="utf-8")
    totals = [r["total_s"] for r in runs]
    print(f"tổng thời gian {totals} s · tệ nhất {max(totals)} s · AC ≤ {LIMIT_S:.0f} s: "
          f"{'ĐẠT' if max(totals) <= LIMIT_S else 'KHÔNG ĐẠT'} · mọi kiểm tra: "
          f"{'ĐẠT' if all(r['all_ok'] for r in runs) else 'CÓ LỖI'}")  # fmt: skip
    return 0 if all(r["all_ok"] and r["ac_60s"] for r in runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
