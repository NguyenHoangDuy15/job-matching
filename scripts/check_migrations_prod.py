"""Kiểm database (mặc định Supabase production) đã chạy đủ db/migrations chưa — chỉ đọc.

    uv run python scripts/check_migrations_prod.py            # mọi migration, DATABASE_URL (.env)
    uv run python scripts/check_migrations_prod.py --from 40  # chỉ từ 0040 trở đi
    uv run python scripts/check_migrations_prod.py --json     # kết quả dạng JSON (CI / báo cáo)

Repo không có bảng ghi migration đã chạy (Tùng chạy tay từng file trên Supabase), nên script suy ra
từ chính file SQL: đọc lần lượt 0001 → mới nhất, gom các đối tượng mỗi file tạo ra rồi kiểm từng
đối tượng có trong catalog của Postgres không.

  hàm       create [or replace] function schema.ten(...)        → pg_proc (theo tên)
  bảng      create table [if not exists] schema.ten              → pg_class
  view      create [or replace] [materialized] view schema.ten   → pg_class
  cột       alter table schema.ten add column [if not exists] c  → pg_attribute
  index     create [unique] index [if not exists] ten on s.bang  → pg_class
  policy    create policy ten on schema.bang                     → pg_policies
  trigger   create trigger ten ... on schema.bang                → pg_trigger
  kiểu      create type schema.ten / alter type ... add value 'v' → pg_type / pg_enum

Đối tượng bị `drop` ở migration sau (đổi chữ ký hàm, đổi tên policy) thì không đòi nữa. Câu lệnh
trong khối `do $$ … $$` cũng được đọc. Phát hiện 03/12/2026: production thiếu 0022 và 0032
(Chấm 1 JD không lưu lịch sử, HR không lưu được tin) dù API và web đã dùng.

Mã thoát: 0 = đủ, 1 = thiếu đối tượng, 2 = không kết nối được.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
MIGRATIONS = ROOT / "db" / "migrations"

_ID = r'"?([a-z_][a-z0-9_]*)"?'
_QN = rf"{_ID}\.{_ID}"  # schema.ten
_IFNE = r"(?:if\s+not\s+exists\s+)?"
_IFE = r"(?:if\s+exists\s+)?"
_PATTERNS = [
    ("function", "add", rf"^create\s+(?:or\s+replace\s+)?function\s+{_QN}"),
    ("table", "add", rf"^create\s+(?:unlogged\s+)?table\s+{_IFNE}{_QN}"),
    ("view", "add", rf"^create\s+(?:or\s+replace\s+)?(?:materialized\s+)?view\s+{_IFNE}{_QN}"),
    ("type", "add", rf"^create\s+type\s+{_QN}"),
    ("function", "drop", rf"^drop\s+function\s+{_IFE}{_QN}"),
    ("table", "drop", rf"^drop\s+table\s+{_IFE}{_QN}"),
    ("view", "drop", rf"^drop\s+(?:materialized\s+)?view\s+{_IFE}{_QN}"),
    ("type", "drop", rf"^drop\s+type\s+{_IFE}{_QN}"),
]
_INDEX = re.compile(rf"^create\s+(?:unique\s+)?index\s+(?:concurrently\s+)?{_IFNE}{_ID}\s+on\s+"
                    rf"(?:only\s+)?{_QN}")  # fmt: skip
_DROP_INDEX = re.compile(rf"^drop\s+index\s+(?:concurrently\s+)?{_IFE}(?:{_ID}\.)?{_ID}")
_POLICY = re.compile(rf"^create\s+policy\s+\"?([^\"\s]+)\"?\s+on\s+{_QN}")
_DROP_POLICY = re.compile(rf"^drop\s+policy\s+{_IFE}\"?([^\"\s]+)\"?\s+on\s+{_QN}")
_TRIGGER = re.compile(
    rf"^create\s+(?:or\s+replace\s+)?(?:constraint\s+)?trigger\s+{_ID}\s.*?\son\s+{_QN}", re.S
)
_DROP_TRIGGER = re.compile(rf"^drop\s+trigger\s+{_IFE}{_ID}\s+on\s+{_QN}")
_ALTER_TABLE = re.compile(rf"^alter\s+table\s+{_IFE}(?:only\s+)?{_QN}\s+(.*)$", re.S)
_ADD_COLUMN = re.compile(rf"add\s+column\s+{_IFNE}{_ID}")
_DROP_COLUMN = re.compile(rf"drop\s+column\s+{_IFE}{_ID}")
_ENUM_VALUE = re.compile(rf"^alter\s+type\s+{_QN}\s+add\s+value\s+{_IFNE}'([^']+)'")
_DOLLAR = re.compile(r"\$([A-Za-z_]*)\$")
# Đối tượng của Supabase / extension: không do migration của nhóm quản lý.
SKIP_SCHEMAS = {"cron", "extensions", "pgmq", "auth", "pg_catalog"}


# ---- đọc SQL --------------------------------------------------------------------------------
def statements(sql: str) -> list[str]:
    """Tách câu lệnh theo ';' ngoài chuỗi '…', chú thích -- và /* */, và thân $tag$ … $tag$."""
    out, buf, i, n = [], [], 0, len(sql)
    while i < n:
        c = sql[i]
        if sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j
            continue
        if sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'" and sql[j + 1 : j + 2] == "'":
                    j += 2
                    continue
                if sql[j] == "'":
                    break
                j += 1
            buf.append(sql[i : j + 1])
            i = j + 1
            continue
        m = _DOLLAR.match(sql, i)
        if m:
            end = sql.find(m.group(0), m.end())
            end = n if end < 0 else end + len(m.group(0))
            buf.append(sql[i:end])
            i = end
            continue
        if c == ";":
            s = "".join(buf).strip()
            if s:
                out.append(s)
            buf = []
        else:
            buf.append(c)
        i += 1
    s = "".join(buf).strip()
    if s:
        out.append(s)
    return out


def _do_body(stmt: str) -> str | None:
    """Thân của khối `do $$ … $$` (câu lệnh bên trong cũng tạo đối tượng)."""
    if not re.match(r"^do\b", stmt, re.I):
        return None
    m = _DOLLAR.search(stmt)
    if not m:
        return None
    end = stmt.find(m.group(0), m.end())
    body = stmt[m.end() : end if end >= 0 else len(stmt)]
    return re.sub(r"^\s*(?:declare\b.*?)?\bbegin\b|\bend\s*;?\s*$", "", body, flags=re.I | re.S)


@dataclass
class Expected:
    """Đối tượng (kind, khóa) → file migration tạo ra nó gần nhất."""

    objects: dict[tuple[str, tuple[str, ...]], str] = field(default_factory=dict)

    def add(self, kind: str, key: tuple[str, ...], source: str) -> None:
        if key[0] not in SKIP_SCHEMAS:
            self.objects[(kind, key)] = source

    def drop(self, kind: str, key: tuple[str, ...]) -> None:
        self.objects.pop((kind, key), None)
        if kind == "table":  # bỏ bảng thì bỏ luôn cột / index / policy / trigger của nó
            for k in [k for k in self.objects if k[0] != "table" and k[1][:2] == key]:
                self.objects.pop(k)


def scan(sql: str, source: str, exp: Expected) -> None:
    for raw in statements(sql):
        stmt = raw.strip().lower()
        body = _do_body(stmt)
        if body is not None:
            scan(body, source, exp)
            continue
        stmt = re.sub(r"\s+", " ", stmt) if not stmt.startswith("create") else stmt
        for kind, action, pat in _PATTERNS:
            m = re.match(pat, stmt, re.S)
            if m:
                key = (m.group(1), m.group(2))
                exp.add(kind, key, source) if action == "add" else exp.drop(kind, key)
                break
        else:
            if m := _INDEX.match(stmt):
                exp.add("index", (m.group(2), m.group(1)), source)
            elif m := _DROP_INDEX.match(stmt):
                for k in [k for k in exp.objects if k[0] == "index" and k[1][1] == m.group(2)]:
                    exp.objects.pop(k)
            elif m := _POLICY.match(stmt):
                exp.add("policy", (m.group(2), m.group(3), m.group(1)), source)
            elif m := _DROP_POLICY.match(stmt):
                exp.drop("policy", (m.group(2), m.group(3), m.group(1)))
            elif m := _TRIGGER.match(stmt):
                exp.add("trigger", (m.group(2), m.group(3), m.group(1)), source)
            elif m := _DROP_TRIGGER.match(stmt):
                exp.drop("trigger", (m.group(2), m.group(3), m.group(1)))
            elif m := _ENUM_VALUE.match(stmt):
                exp.add("enum_value", (m.group(1), m.group(2), m.group(3)), source)
            elif m := _ALTER_TABLE.match(stmt):
                schema, table, rest = m.groups()
                for c in _ADD_COLUMN.findall(rest):
                    exp.add("column", (schema, table, c), source)
                for c in _DROP_COLUMN.findall(rest):
                    exp.drop("column", (schema, table, c))


def expected_objects(paths: list[Path]) -> Expected:
    exp = Expected()
    for p in sorted(paths):
        scan(p.read_text(encoding="utf-8"), p.name, exp)
    return exp


# ---- catalog --------------------------------------------------------------------------------
CATALOG_SQL = {
    "function": """select n.nspname, p.proname from pg_proc p
                   join pg_namespace n on n.oid = p.pronamespace""",
    "table": """select n.nspname, c.relname from pg_class c
                join pg_namespace n on n.oid = c.relnamespace where c.relkind in ('r', 'p')""",
    "view": """select n.nspname, c.relname from pg_class c
               join pg_namespace n on n.oid = c.relnamespace where c.relkind in ('v', 'm')""",
    "index": """select n.nspname, c.relname from pg_class c
                join pg_namespace n on n.oid = c.relnamespace where c.relkind in ('i', 'I')""",
    "type": """select n.nspname, t.typname from pg_type t
               join pg_namespace n on n.oid = t.typnamespace""",
    "column": """select n.nspname, c.relname, a.attname from pg_attribute a
                 join pg_class c on c.oid = a.attrelid join pg_namespace n on n.oid = c.relnamespace
                 where a.attnum > 0 and not a.attisdropped""",
    "policy": "select schemaname, tablename, policyname from pg_policies",
    "trigger": """select n.nspname, c.relname, t.tgname from pg_trigger t
                  join pg_class c on c.oid = t.tgrelid join pg_namespace n on n.oid = c.relnamespace
                  where not t.tgisinternal""",
    "enum_value": """select n.nspname, t.typname, e.enumlabel from pg_enum e
                     join pg_type t on t.oid = e.enumtypid
                     join pg_namespace n on n.oid = t.typnamespace""",
}


def catalog(conn) -> dict[str, set[tuple[str, ...]]]:
    return {kind: {tuple(r) for r in conn.execute(sql).fetchall()}
            for kind, sql in CATALOG_SQL.items()}  # fmt: skip


def missing(exp: Expected, cat: dict[str, set]) -> dict[str, list[str]]:
    """file migration → các đối tượng chưa có, sắp theo file."""
    out: dict[str, list[str]] = {}
    for (kind, key), src in sorted(exp.objects.items(), key=lambda kv: (kv[1], kv[0])):
        if key in cat[kind]:
            continue
        out.setdefault(src, []).append(f"{kind} {'.'.join(key)}")
    return out


# ---- chạy -----------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="start", type=int, default=1, help="chỉ báo từ migration số này")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--env", default="DATABASE_URL", help="biến môi trường chứa chuỗi kết nối")
    args = ap.parse_args(argv)

    import psycopg

    from ingestion.crawl import load_env_file

    load_env_file((args.env,))
    dsn = os.environ.get(args.env, "").replace("+psycopg", "")
    if not dsn:
        print(f"thiếu {args.env}")
        return 2
    paths = sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql"))
    exp = expected_objects(paths)
    try:
        with psycopg.connect(dsn, connect_timeout=10) as conn:
            conn.execute("set transaction read only")
            cat = catalog(conn)
    except psycopg.OperationalError as e:
        print(f"không kết nối được: {type(e).__name__}")
        return 2
    miss = {f: v for f, v in missing(exp, cat).items() if int(f[:4]) >= args.start}
    checked = [p.name for p in paths if int(p.name[:4]) >= args.start]
    if args.json:
        print(json.dumps({"checked": len(checked), "objects": len(exp.objects),
                          "missing": miss}, ensure_ascii=False, indent=1))  # fmt: skip
    else:
        print(f"{len(checked)} migration · {len(exp.objects)} đối tượng khai báo")
        for name in checked:
            if name in miss:
                print(f"  THIẾU  {name}")
                for o in miss[name]:
                    print(f"           {o}")
        ok = len(checked) - len(miss)
        print(f"→ {ok}/{len(checked)} migration đủ" + ("" if not miss else
              f"; chạy lại trên DB: {', '.join(sorted(miss))}"))  # fmt: skip
    return 1 if miss else 0


if __name__ == "__main__":
    sys.exit(main())
