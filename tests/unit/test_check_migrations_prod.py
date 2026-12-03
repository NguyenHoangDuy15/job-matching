"""scripts/check_migrations_prod.py: đọc đúng đối tượng mỗi migration tạo ra (không cần DB)."""

from scripts.check_migrations_prod import (
    MIGRATIONS,
    Expected,
    expected_objects,
    missing,
    scan,
    statements,
)

SQL = """
-- chú thích có dấu ; không tách câu
create table if not exists app.notes (id bigint primary key, body text default 'a;b');
create or replace function api.save_note(p jsonb) returns bigint
language plpgsql as $fn$
begin
  insert into app.notes(body) values ('x;y'); -- ; trong thân hàm
  return 1;
end $fn$;
alter table app.notes add column if not exists tag text, add column owner uuid;
create unique index if not exists notes_tag_idx on app.notes (tag);
create policy notes_read on app.notes for select to authenticated using (true);
create trigger notes_touch before update on app.notes
  for each row execute function app.touch();
alter type ops.run_status add value if not exists 'queued' before 'running';
do $$ begin
  create policy notes_write on app.notes for insert to authenticated with check (true);
exception when duplicate_object then null; end $$;
create or replace view api.v_notes as select id from app.notes;
/* bị thay ở dưới */
create or replace function api.old_fn() returns int language sql as $$ select 1 $$;
drop function if exists api.old_fn();
drop policy if exists notes_read on app.notes;
create policy notes_read_v2 on app.notes for select to authenticated using (true);
select cron.schedule('x', '* * * * *', $$select 1$$);
"""


def objects(sql: str = SQL) -> set[tuple[str, tuple[str, ...]]]:
    exp = Expected()
    scan(sql, "0099_x.sql", exp)
    return set(exp.objects)


def test_statements_respect_quotes_comments_and_dollar_bodies():
    st = statements(SQL)
    fn = next(s for s in st if s.startswith("create or replace function api.save_note"))
    assert "values ('x;y')" in fn and fn.rstrip().endswith("end $fn$")
    assert any("default 'a;b'" in s for s in st)


def test_scan_collects_every_kind():
    got = objects()
    assert ("table", ("app", "notes")) in got
    assert ("function", ("api", "save_note")) in got
    assert ("column", ("app", "notes", "tag")) in got and (
        "column",
        ("app", "notes", "owner"),
    ) in got
    assert ("index", ("app", "notes_tag_idx")) in got
    assert ("trigger", ("app", "notes", "notes_touch")) in got
    assert ("enum_value", ("ops", "run_status", "queued")) in got
    assert ("policy", ("app", "notes", "notes_write")) in got  # trong khối do $$
    assert ("view", ("api", "v_notes")) in got


def test_dropped_objects_are_not_expected():
    got = objects()
    assert ("function", ("api", "old_fn")) not in got
    assert ("policy", ("app", "notes", "notes_read")) not in got
    assert ("policy", ("app", "notes", "notes_read_v2")) in got
    assert not any(k[1][0] == "cron" for k in got)


def test_missing_groups_by_migration_file():
    exp = Expected()
    scan(SQL, "0099_x.sql", exp)
    cat = {k: set() for k in ("function", "table", "view", "index", "type", "column", "policy",
                              "trigger", "enum_value")}  # fmt: skip
    for kind, key in exp.objects:
        cat[kind].add(key)
    cat["function"].discard(("api", "save_note"))
    assert missing(exp, cat) == {"0099_x.sql": ["function api.save_note"]}


def test_real_migrations_parse():
    """Bộ migration thật: đủ các đối tượng đã từng thiếu trên production (03/12/2026)."""
    exp = expected_objects(sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")))
    src = {key: f for (kind, key), f in exp.objects.items() if kind == "function"}
    assert src[("api", "save_single_match")].startswith("0022")
    assert src[("api", "hr_save_job")].startswith("0032")
    assert len(exp.objects) > 300
