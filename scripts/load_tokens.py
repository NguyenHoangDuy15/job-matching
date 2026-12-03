"""S7-D04: chuẩn bị và dọn dữ liệu cho kiểm thử tải k6 (tests/load/topn.js).

    # 1. Lấy JWT + CV cho từng tài khoản người tìm việc thử (đọc data/load/accounts.csv)
    uv run python scripts/load_tokens.py tokens
    # 2. Chạy k6 (xem tests/load/topn.js)
    # 3. Xóa các lượt chấm k6 vừa tạo của tài khoản thử (GHI production, cần duyệt)
    uv run python scripts/load_tokens.py cleanup --since "2026-12-16 09:00+07"

data/load/accounts.csv (gitignored, KHÔNG commit): email,password — mỗi dòng một tài khoản người tìm
việc thử đã có ít nhất 1 CV đọc xong (vd. tải 1 CV từ data/qa/cv_batch_50). Cần SUPABASE_URL +
SUPABASE_PUBLISHABLE_KEY (khóa công khai) trong .env; bước cleanup cần DATABASE_URL.
JWT Supabase hết hạn sau 1 giờ: lấy lại ngay trước khi chạy k6.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ingestion.crawl import load_env_file  # noqa: E402

ACCOUNTS = ROOT / "data" / "load" / "accounts.csv"
USERS = ROOT / "data" / "load" / "users.json"


def sign_in(http: httpx.Client, url: str, key: str, email: str, password: str) -> dict:
    r = http.post(f"{url}/auth/v1/token", params={"grant_type": "password"},
                  headers={"apikey": key}, json={"email": email, "password": password})  # fmt: skip
    r.raise_for_status()
    return r.json()


def parsed_cv(http: httpx.Client, url: str, key: str, token: str) -> str | None:
    r = http.get(f"{url}/rest/v1/v_my_cvs",
                 params={"select": "id,parse_status,created_at", "parse_status": "eq.parsed",
                         "order": "created_at.desc", "limit": "1"},
                 headers={"apikey": key, "Authorization": f"Bearer {token}",
                          "Accept-Profile": "api"})  # fmt: skip
    r.raise_for_status()
    rows = r.json()
    return rows[0]["id"] if rows else None


def cmd_tokens(args) -> int:
    load_env_file(("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY"))
    url, key = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    if not url or not key:
        print("thiếu SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY trong .env")
        return 2
    users, missing = [], []
    with httpx.Client(timeout=20) as http, ACCOUNTS.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            s = sign_in(http, url, key, row["email"].strip(), row["password"])
            cv = parsed_cv(http, url, key, s["access_token"])
            if cv is None:
                missing.append(row["email"])
                continue
            users.append({"token": s["access_token"], "cv_id": cv, "user_id": s["user"]["id"]})
    USERS.write_text(json.dumps(users), encoding="utf-8")
    print(f"→ {USERS}: {len(users)} tài khoản có CV · thiếu CV: {len(missing)}")
    for e in missing:
        print(f"  ! {e}: chưa có CV đọc xong")
    return 0 if users else 1


def cmd_cleanup(args) -> int:
    import psycopg

    load_env_file(("DATABASE_URL",))
    ids = [u["user_id"] for u in json.loads(USERS.read_text(encoding="utf-8"))]
    with psycopg.connect(os.environ["DATABASE_URL"].replace("+psycopg", "")) as c:
        n = c.execute(
            "delete from app.match_requests where kind = 'seeker_topn' and requester_id = any(%s)"
            " and created_at >= %s::timestamptz",
            (ids, args.since),
        ).rowcount  # match_results xóa theo (on delete cascade)
        if not args.yes:
            c.rollback()
            print(f"sẽ xóa {n} lượt chấm của {len(ids)} tài khoản thử (chạy lại với --yes để xóa)")
            return 0
    print(f"đã xóa {n} lượt chấm của {len(ids)} tài khoản thử")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tokens").set_defaults(fn=cmd_tokens)
    c = sub.add_parser("cleanup")
    c.add_argument("--since", required=True, help="thời điểm bắt đầu chạy k6")
    c.add_argument("--yes", action="store_true")
    c.set_defaults(fn=cmd_cleanup)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
