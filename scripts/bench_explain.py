"""S7-D02: đo POST /explain trên API đã triển khai — AC "lần 2 trả từ cache ≤ 200 ms".

    API_URL=https://<api>.onrender.com EXPLAIN_TOKEN=<JWT tài khoản thử> \
      uv run python scripts/bench_explain.py 77:1 77:2 77:3 ...   (request_id:rank)

Mỗi cặp: lần 1 (có thể gọi Gemini), lần 2 (cache RAM), lần 3 bỏ qua RAM (cache app.explanations
qua RPC kiểm quyền). In thời gian phía client và Server-Timing. Ghi production: app.explanations,
ops.llm_usage (cần duyệt). KHÔNG commit token.
"""

from __future__ import annotations

import os
import statistics
import sys
import time

import httpx


def q(vals, p):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, round(p * (len(vals) - 1)))] if vals else 0


def server_timing(h: str) -> dict:
    out = {}
    for part in (h or "").split(","):
        name, _, dur = part.strip().partition(";dur=")
        if dur:
            out[name] = float(dur)
    return out


def main(argv: list[str]) -> int:
    api, token = os.environ.get("API_URL"), os.environ.get("EXPLAIN_TOKEN")
    if not api or not token or not argv:
        print(__doc__)
        return 2
    pairs = [tuple(int(x) for x in a.split(":")) for a in argv]
    rows = {"first": [], "memory": [], "db": []}
    with httpx.Client(base_url=api, timeout=30, headers={"Authorization": f"Bearer {token}"}) as c:
        c.get("/health")  # đánh thức Render
        for req, rank in pairs:
            for label, extra in (("first", {}), ("memory", {}), ("db", {"bypass_memory": True})):
                t = time.perf_counter()
                r = c.post("/explain", json={"request_id": req, "rank": rank, **extra})
                ms = (time.perf_counter() - t) * 1000
                st = server_timing(r.headers.get("server-timing", ""))
                b = (
                    r.json()
                    if r.headers.get("content-type", "").startswith("application/json")
                    else {}
                )
                rows[label].append(ms)
                print(
                    f"{req}:{rank:<3} {label:<6} {r.status_code} {ms:7.0f} ms client · server "
                    f"{st.get('total', 0):6.0f} ms · {b.get('source')} {b.get('cache') or ''} "
                    f"{b.get('reason') or ''}"
                )
    for label, v in rows.items():
        print(
            f"{label:<6} p50 {statistics.median(v):.0f} ms · p95 {q(v, 0.95):.0f} ms · "
            f"max {max(v):.0f} ms (n={len(v)})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
