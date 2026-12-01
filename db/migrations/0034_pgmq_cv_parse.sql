-- =====================================================================================
--  Migration 0034 — Hàng đợi pgmq cv_parse, Realtime app.cvs và tổng hợp lô (S6-T02, US-24)
--    1. Extension pgmq + queue 'cv_parse' (chỉ bật khi Postgres có pgmq như Supabase;
--       CI Postgres 16 trống tự bỏ qua an toàn). Không cấp quyền pgmq cho anon/authenticated.
--    2. Publication supabase_realtime: thêm bảng app.cvs để UI theo dõi queued → parsing → parsed/failed.
--    3. app.refresh_cv_batch_status(batch_id): tổng hợp trạng thái lô từ app.cvs (chỉ server/worker).
--       Tất cả file đã terminal (queued = 0 và parsing = 0):
--         - failed = 0 và parsed > 0 → 'completed'
--         - có ít nhất 1 failed      → 'completed_with_errors'
--  Chạy lại nhiều lần được. Cần 0033.
-- =====================================================================================

-- 1. Extension pgmq và hàng đợi cv_parse ------------------------------------------------
do $$ begin
  if exists (select 1 from pg_available_extensions where name = 'pgmq') then
    create extension if not exists pgmq;
    if not exists (
      select 1 from information_schema.tables
       where table_schema = 'pgmq' and table_name = 'q_cv_parse'
    ) then
      execute 'select pgmq.create(''cv_parse'')';
    end if;
    -- Không cấp quyền hàng đợi cho trình duyệt (anon / authenticated)
    execute 'revoke all on schema pgmq from public, anon, authenticated';
  end if;
end $$;

-- 2. Realtime cho app.cvs (client chỉ nhận dòng qua RLS của app.cvs) --------------------
do $$ begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime')
     and not exists (
       select 1 from pg_publication_tables
        where pubname = 'supabase_realtime' and schemaname = 'app' and tablename = 'cvs'
     ) then
    execute 'alter publication supabase_realtime add table app.cvs';
  end if;
end $$;

-- 3. Tổng hợp trạng thái lô từ app.cvs (worker gọi sau mỗi CV terminal) ----------------
create or replace function app.refresh_cv_batch_status(p_batch_id uuid)
returns text
language plpgsql set search_path = '' as $$
declare
  v_total   integer;
  v_pending integer;
  v_parsed  integer;
  v_failed  integer;
  v_next    text;
begin
  if p_batch_id is null then
    return null;
  end if;

  select count(*),
         count(*) filter (where parse_status in ('queued', 'parsing')),
         count(*) filter (where parse_status = 'parsed'),
         count(*) filter (where parse_status = 'failed')
    into v_total, v_pending, v_parsed, v_failed
    from app.cvs
   where batch_id = p_batch_id;

  if v_total = 0 then
    v_next := 'uploading';
  elsif v_pending > 0 then
    v_next := 'processing';
  elsif v_failed > 0 then
    v_next := 'completed_with_errors';
  else
    v_next := 'completed';
  end if;

  update app.cv_batches
     set status       = v_next,
         completed_at = case
                          when v_next in ('completed', 'completed_with_errors')
                          then coalesce(completed_at, now())
                          else null
                        end
   where id = p_batch_id;

  return v_next;
end $$;

comment on function app.refresh_cv_batch_status(uuid) is
  'Tổng hợp trạng thái app.cv_batches từ app.cvs (S6-T02). Chỉ worker / server được gọi.';
revoke all on function app.refresh_cv_batch_status(uuid) from public, anon, authenticated;
