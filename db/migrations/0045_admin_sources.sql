-- =====================================================================================
--  Migration 0045 — Quản trị nguồn crawl: view v_admin_sources, cứng hóa bật/tắt nguồn
--  và RPC api.admin_request_crawl tạo ops.crawl_runs trạng thái queued (S7-T02, US-31)
--    1. Thêm trạng thái 'queued' cho ops.run_status; thêm trigger & requested_by cho ops.crawl_runs.
--    2. Cập nhật api.v_admin_crawl_runs (thêm trigger, requested_by ở cuối).
--    3. View api.v_admin_sources (security_invoker = true): cấu hình nguồn, lần chạy cuối,
--       cờ đang chạy, số lượt và tỉ lệ lỗi 7 ngày. Chỉ admin hoạt động thấy.
--    4. Cứng hóa api.admin_toggle_source: kiểm tồn tại (P0002), không ghi audit nếu không đổi.
--    5. RPC api.admin_request_crawl(source_id): kiểm admin, khóa dòng ops.sources, từ chối nguồn tắt,
--       chống bấm trùng (đang queued/running hoặc chạy tay trong 10 phút gần nhất), chèn ops.crawl_runs
--       trạng thái queued + trigger='manual' + requested_by, ghi audit source_run_requested.
--    6. RPC api.admin_fail_queued_crawl(run_id, reason): đánh dấu failed nếu bước gọi GitHub dispatch lỗi.
--  Chạy lại nhiều lần được. Cần 0001, 0018.
-- =====================================================================================

-- 1. Thêm 'queued' vào enum ops.run_status và cột trigger / requested_by ----------------
alter type ops.run_status add value if not exists 'queued' before 'running';

alter table ops.crawl_runs
  add column if not exists trigger text not null default 'schedule'
    check (trigger in ('schedule', 'manual', 'backfill')),
  add column if not exists requested_by uuid references auth.users on delete set null;

-- Đồng bộ các dòng cũ có run_type = 'manual'/'backfill' sang đúng cột trigger
update ops.crawl_runs
   set trigger = run_type
 where run_type in ('manual', 'backfill')
   and trigger = 'schedule';

create index if not exists crawl_runs_source_manual_idx
  on ops.crawl_runs (source_id, started_at desc)
  where trigger = 'manual';

-- 2. Bổ sung trigger & requested_by ở cuối api.v_admin_crawl_runs -----------------------
create or replace view api.v_admin_crawl_runs with (security_invoker = true) as
select r.id, r.source_id, s.code as source_code, s.name as source_name,
       r.run_type, r.status, r.started_at, r.finished_at,
       extract(epoch from (r.finished_at - r.started_at))::numeric(12,1) as duration_s,
       r.pages_fetched, r.items_seen, r.items_new, r.items_updated, r.items_closed,
       r.http_errors, r.error_sample,
       q.completeness, q.validity, q.uniqueness, q.salary_parsed_pct, q.province_parsed_pct,
       q.schema_errors, q.freshness_hours, q.details as quality_details,
       r.trigger, r.requested_by
  from ops.crawl_runs r
  join ops.sources s on s.id = r.source_id
  left join ops.quality_reports q on q.run_id = r.id;

grant select on api.v_admin_crawl_runs to authenticated;
revoke all on api.v_admin_crawl_runs from anon;

-- 3. View quản trị nguồn crawl (chỉ admin hoạt động đọc được) ---------------------------
create or replace view api.v_admin_sources
with (security_invoker = true) as
select
  s.id,
  s.code,
  s.name,
  s.base_url,
  s.method,
  s.rate_limit_ms,
  s.is_enabled,
  s.hourly_enabled,
  s.robots_checked_at,
  s.tos_note,
  lr.id            as last_run_id,
  lr.status        as last_run_status,
  lr.run_type      as last_run_type,
  lr.started_at    as last_run_started_at,
  lr.finished_at   as last_run_finished_at,
  lr.items_seen    as last_items_seen,
  lr.items_new     as last_items_new,
  lr.items_updated as last_items_updated,
  lr.items_closed  as last_items_closed,
  lr.http_errors   as last_http_errors,
  coalesce(act.has_active, false) as has_active_run,
  coalesce(w7.runs_7d, 0)::integer as runs_7d,
  coalesce(w7.failed_7d, 0)::integer as failed_runs_7d,
  case
    when coalesce(w7.runs_7d, 0) > 0
      then round(w7.failed_7d::numeric / w7.runs_7d::numeric, 4)::numeric(5,4)
    else null
  end as error_rate_7d
from ops.sources s
left join lateral (
  select r.id, r.status, r.run_type, r.started_at, r.finished_at,
         r.items_seen, r.items_new, r.items_updated, r.items_closed, r.http_errors
    from ops.crawl_runs r
   where r.source_id = s.id
   order by r.started_at desc, r.id desc
   limit 1
) lr on true
left join lateral (
  select exists (
    select 1
      from ops.crawl_runs r
     where r.source_id = s.id
       and r.status::text in ('queued', 'running')
       and r.started_at >= now() - interval '2 hours'
  ) as has_active
) act on true
left join lateral (
  select count(*) as runs_7d,
         count(*) filter (where r.status::text = 'failed') as failed_7d
    from ops.crawl_runs r
   where r.source_id = s.id
     and r.started_at >= now() - interval '7 days'
) w7 on true
where app.jwt_role() = 'admin' and app.is_active_user();

comment on view api.v_admin_sources is
  'Cấu hình nguồn crawl kèm lần chạy cuối, cờ đang chạy và tỉ lệ lỗi 7 ngày cho /admin/nguon (S7-T02).';
revoke all on api.v_admin_sources from public, anon;
grant select on api.v_admin_sources to authenticated;

-- 4. Cứng hóa api.admin_toggle_source: kiểm tồn tại, bỏ qua audit khi không đổi ---------
create or replace function api.admin_toggle_source(
  p_source_id      smallint,
  p_is_enabled     boolean,
  p_hourly_enabled boolean default null
) returns void language plpgsql security definer set search_path = '' as $$
declare
  v_old         record;
  v_next_hourly boolean;
begin
  if app.jwt_role() <> 'admin' or not app.is_active_user() then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_source_id is null or p_is_enabled is null then
    raise exception 'source_id and is_enabled are required' using errcode = '22023';
  end if;

  select id, code, is_enabled, hourly_enabled
    into v_old
    from ops.sources
   where id = p_source_id
   for update;

  if not found then
    raise exception 'source not found' using errcode = 'P0002';
  end if;

  v_next_hourly := coalesce(p_hourly_enabled, v_old.hourly_enabled);
  if v_old.is_enabled = p_is_enabled and v_old.hourly_enabled = v_next_hourly then
    return;
  end if;

  update ops.sources
     set is_enabled     = p_is_enabled,
         hourly_enabled = v_next_hourly
   where id = p_source_id;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (
    auth.uid(),
    'admin',
    'source_toggled',
    'source',
    p_source_id::text,
    jsonb_build_object(
      'code',        v_old.code,
      'old_enabled', v_old.is_enabled,
      'new_enabled', p_is_enabled,
      'old_hourly',  v_old.hourly_enabled,
      'new_hourly',  v_next_hourly
    )
  );
end $$;

revoke all on function api.admin_toggle_source(smallint, boolean, boolean) from public, anon;
grant execute on function api.admin_toggle_source(smallint, boolean, boolean) to authenticated;

-- 5. RPC tạo ops.crawl_runs queued cho nút "Chạy ngay" (chống bấm liên tục) -------------
create or replace function api.admin_request_crawl(p_source_id smallint)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_src        record;
  v_run_id     bigint;
  v_started_at timestamptz;
begin
  if app.jwt_role() <> 'admin' or not app.is_active_user() then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_source_id is null then
    raise exception 'source_id is required' using errcode = '22023';
  end if;

  select id, code, name, is_enabled
    into v_src
    from ops.sources
   where id = p_source_id
   for update;

  if not found then
    raise exception 'source not found' using errcode = 'P0002';
  end if;

  if not v_src.is_enabled then
    raise exception 'source is disabled' using errcode = '22023';
  end if;

  if exists (
    select 1
      from ops.crawl_runs
     where source_id = p_source_id
       and status::text in ('queued', 'running')
       and started_at >= now() - interval '2 hours'
  ) then
    raise exception 'crawl run already active' using errcode = '23505';
  end if;

  if exists (
    select 1
      from ops.crawl_runs
     where source_id = p_source_id
       and trigger = 'manual'
       and started_at >= now() - interval '10 minutes'
  ) then
    raise exception 'crawl cooldown active' using errcode = '23505';
  end if;

  insert into ops.crawl_runs (source_id, run_type, trigger, status, requested_by)
  values (p_source_id, 'manual', 'manual', 'queued'::ops.run_status, auth.uid())
  returning id, started_at into v_run_id, v_started_at;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (
    auth.uid(),
    'admin',
    'source_run_requested',
    'source',
    p_source_id::text,
    jsonb_build_object(
      'source_code', v_src.code,
      'run_id',      v_run_id
    )
  );

  return jsonb_build_object(
    'run_id',      v_run_id,
    'source_id',   v_src.id,
    'source_code', v_src.code,
    'source_name', v_src.name,
    'status',      'queued',
    'started_at',  v_started_at
  );
end $$;

comment on function api.admin_request_crawl(smallint) is
  'Admin tạo bản ghi ops.crawl_runs (queued/manual) trước khi gọi GitHub Actions workflow_dispatch (S7-T02).';
revoke all on function api.admin_request_crawl(smallint) from public, anon;
grant execute on function api.admin_request_crawl(smallint) to authenticated;

-- 6. Đánh dấu failed cho bản ghi queued nếu gọi GitHub dispatch thất bại ----------------
create or replace function api.admin_fail_queued_crawl(
  p_run_id bigint,
  p_reason text default 'dispatch_failed'
)
returns void
language plpgsql security definer set search_path = '' as $$
declare
  v_reason text := left(coalesce(nullif(btrim(p_reason), ''), 'dispatch_failed'), 500);
begin
  if app.jwt_role() <> 'admin' or not app.is_active_user() then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  update ops.crawl_runs
     set status       = 'failed'::ops.run_status,
         finished_at  = now(),
         error_sample = v_reason
   where id = p_run_id
     and status::text = 'queued'
     and requested_by = auth.uid();
end $$;

comment on function api.admin_fail_queued_crawl(bigint, text) is
  'Đánh dấu failed cho dòng ops.crawl_runs queued khi bước dispatch GitHub Actions lỗi (S7-T02).';
revoke all on function api.admin_fail_queued_crawl(bigint, text) from public, anon;
grant execute on function api.admin_fail_queued_crawl(bigint, text) to authenticated;

notify pgrst, 'reload schema';
