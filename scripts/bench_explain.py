"""S7-D02: đo POST /explain trên API đã triển khai — AC "lần 2 trả từ cache ≤ 200 ms".

    API_URL=https://<api>.onrender.com EXPLAIN_TOKEN=<JWT tài khoản thử> \
      uv run python scripts/bench_explain.py 77:1 77:2 77:3 ...   (request_id:rank)

    # Không có JWT: tự đăng nhập tài khoản thử trong .env (SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY,
    # EXPLAIN_EMAIL, EXPLAIN_PASSWORD) và lấy 10 dòng của lượt Top N gần nhất của tài khoản đó
    uv run python scripts/bench_explain.py --auto 10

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


def auto_login(n: int) -> tuple[str | None, list[tuple[int, int]]]:
    """JWT của tài khoản thử + n cặp (request_id, rank) của lượt Top N gần nhất (đọc bằng JWT)."""
    sys.path.insert(0, "src")
    from ingestion.crawl import load_env_file

    load_env_file(("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "EXPLAIN_EMAIL", "EXPLAIN_PASSWORD",
                   "API_URL"))  # fmt: skip
    url, key = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    email, pw = os.environ.get("EXPLAIN_EMAIL", ""), os.environ.get("EXPLAIN_PASSWORD", "")
    if not (url and key and email and pw):
        print("thiếu SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY / EXPLAIN_EMAIL / EXPLAIN_PASSWORD")
        return None, []
    with httpx.Client(timeout=20) as h:
        r = h.post(f"{url}/auth/v1/token", params={"grant_type": "password"},
                   headers={"apikey": key}, json={"email": email, "password": pw})  # fmt: skip
        r.raise_for_status()
        token = r.json()["access_token"]
        r = h.get(f"{url}/rest/v1/v_my_match_history",
                  params={"select": "id,result_count", "result_count": "gt.0",
                          "order": "created_at.desc", "limit": "1"},
                  headers={"apikey": key, "Authorization": f"Bearer {token}",
                           "Accept-Profile": "api"})  # fmt: skip
        r.raise_for_status()
        rows = r.json()
    if not rows:
        print("tài khoản thử chưa có lượt Top N nào: chạy Việc phù hợp trên web một lần trước")
        return token, []
    req, count = rows[0]["id"], rows[0]["result_count"]
    return token, [(req, rank) for rank in range(1, min(n, count) + 1)]


def main(argv: list[str]) -> int:
    api, token = os.environ.get("API_URL"), os.environ.get("EXPLAIN_TOKEN")
    if argv[:1] == ["--auto"]:
        token, pairs = auto_login(int(argv[1]) if len(argv) > 1 else 10)
        api = os.environ.get("API_URL") or "https://jobmatch-cv-api.onrender.com"
        if not token or not pairs:
            return 2
    else:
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
