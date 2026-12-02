"""Đo AC S6-D03 "50 CV ≤ 60 giây": worker lô CV thật (ParsePool + Workers AI) trên 50 file CV.

    uv run python scripts/bench_cv_batch.py --workers 1 --workers 2
    uv run python scripts/bench_cv_batch.py --dirs data/cv_real --n 50 --workers 2

Hàng đợi và DB giả trong RAM (không ghi Supabase), Storage giả đọc file trên máy; đọc CV, che
PII, tách mục, kỹ năng, cắt đoạn và vector hóa là code thật của worker (`CvBatchWorker`). Ít hơn
`--n` file thì lặp lại danh sách (mỗi lần lặp vẫn đọc và vector hóa lại, không có cache).
Chỉ in số đo và mã lỗi, không in nội dung CV. Cần CF_ACCOUNT_ID / CF_API_TOKEN trong .env.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DEFAULT_DIRS = ("data/cv_real", "data/eval/label_pool/cv_sim", "tests/fixtures/cv/samples")
ORG = "b0000000-0000-0000-0000-0000000000aa"
LIMIT_S = 60.0


class MemStore:
    """pgmq + app.cvs trong RAM: đủ để worker chạy đúng luồng thật, đếm trạng thái cuối."""

    def __init__(self, files: list[tuple[str, bytes, str]]):
        from batch.cv_worker import CvRecord, QueueMessage

        self.records, self.queue, self.status, self.chunks = {}, [], {}, {}
        for i, (cv_id, data, ext) in enumerate(files, 1):
            sha = hashlib.sha256(data).hexdigest()
            self.records[cv_id] = CvRecord(cv_id, ORG, 1, None, f"o/{ORG}/1/{cv_id}{ext}", sha,
                                           "queued")  # fmt: skip
            self.queue.append(QueueMessage(i, 1, {"cv_id": cv_id, "file_sha256": sha}))

    def read_messages(self, queue_name, vt_seconds, batch_size):
        out, self.queue = self.queue[:batch_size], self.queue[batch_size:]
        return out

    def load_cv(self, cv_id):
        return self.records.get(cv_id)

    def mark_parsing(self, cv_id):
        self.status[cv_id] = "parsing"

    def mark_queued(self, cv_id):
        self.status[cv_id] = "queued"

    def delete_message(self, queue_name, msg_id):
        pass

    def commit_parsed(self, *, cv_id, chunks, vectors, parsed, **kw):
        assert len(chunks) == len(vectors)
        self.status[cv_id], self.chunks[cv_id] = "parsed", len(chunks)
        return len(parsed["profile"].get("skills") or [])

    def commit_failed(self, *, cv_id, error_code, **kw):
        self.status[cv_id] = f"failed:{error_code}"


class FileStorage:
    def __init__(self, files):
        self.by_path = {f"o/{ORG}/1/{cv_id}{ext}": data for cv_id, data, ext in files}

    def download(self, path):
        return self.by_path[path]


def load_files(dirs: list[str], n: int) -> list[tuple[str, bytes, str]]:
    paths = sorted(p for d in dirs for p in (ROOT / d).glob("*")
                   if p.suffix.lower() in (".pdf", ".docx"))  # fmt: skip
    if not paths:
        raise SystemExit("Không thấy file CV nào trong " + ", ".join(dirs))
    out = []
    for i in range(n):
        p = paths[i % len(paths)]
        out.append((f"00000000-0000-0000-0000-{i + 1:012d}", p.read_bytes(), p.suffix.lower()))
    return out


def run(files, workers: int, batch_size: int, timeout: float, pipeline: bool = True) -> dict:
    from api.worker import ParsePool
    from batch.cv_worker import CvBatchWorker, WorkerConfig
    from embedding.embedder import from_env

    embedder = from_env()
    if embedder is None:
        raise SystemExit("Chưa cấu hình embedder (CF_ACCOUNT_ID / CF_API_TOKEN).")
    t = time.perf_counter()
    pool = ParsePool(workers, timeout)
    ok = pool.warm()
    warm_s = time.perf_counter() - t
    try:
        store = MemStore(files)
        worker = CvBatchWorker(store, FileStorage(files), embedder,
                               config=WorkerConfig(batch_size=batch_size, workers=workers,
                                                   pipeline=pipeline),
                               parse_fn=pool.run)  # fmt: skip
        t = time.perf_counter()
        summary = worker.run_until_empty()
        run_s = time.perf_counter() - t
    finally:
        pool.close()
    per_cv = sorted(o.elapsed_ms for o in summary.outcomes)
    statuses: dict[str, int] = {}
    for s in store.status.values():
        statuses[s] = statuses.get(s, 0) + 1
    return {
        "workers": workers,
        "batch_size": batch_size,
        "pipeline": pipeline,
        "n_cv": len(files),
        "warm_ok": ok,
        "warm_s": round(warm_s, 1),
        "run_s": round(run_s, 1),
        "total_s": round(warm_s + run_s, 1),
        "ac_60s": warm_s + run_s <= LIMIT_S,
        "statuses": statuses,
        "chunks": int(summary.stats.get("chunks", 0)),
        "embed_calls": int(summary.stats.get("embed_calls", 0)),
        "stage_s": {
            k[:-3]: round(v / 1000, 1) for k, v in summary.stats.items() if k.endswith("_ms")
        },  # fmt: skip
        "batch_done_s_p50_max": [
            round(per_cv[len(per_cv) // 2] / 1000, 1),
            round(per_cv[-1] / 1000, 1),
        ],  # fmt: skip
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dirs", nargs="+", default=list(DEFAULT_DIRS))
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--workers", type=int, action="append")
    ap.add_argument("--batch-size", type=int, default=10)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--no-pipeline", action="store_true", help="tắt chạy chồng (S6-D06) để so")
    args = ap.parse_args()
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    files = load_files(args.dirs, args.n)
    print(f"{len(files)} CV từ {len({h for _, h, _ in files})} file khác nhau", flush=True)
    for w in args.workers or [1]:
        print(json.dumps(run(files, w, args.batch_size, args.timeout, not args.no_pipeline),
                         ensure_ascii=False),
              flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
