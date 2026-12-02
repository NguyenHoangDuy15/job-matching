-- =====================================================================================
--  Migration 0035 — Màn hình tiến độ xử lý lô CV (S6-T03, US-24)
--    1. api.v_hr_cv_batches        : danh sách lô CV của công ty kèm số đếm theo trạng thái.
--    2. api.v_hr_cv_batch_progress : từng file trong lô (KHÔNG lộ storage_path), trạng thái,
--                                    mã lỗi và tổng đếm theo lô (window count từ app.cvs).
--    3. api.hr_retry_batch_cv      : HR thử xử lý lại một file `failed` trong lô của công ty
--                                    (đưa về `queued`, cập nhật lô `processing`, enqueue lại pgmq).
--  Chạy lại nhiều lần được. Cần 0033, 0034.
-- =====================================================================================

-- 1. Danh sách lô CV của công ty --------------------------------------------------------
create or replace view api.v_hr_cv_batches
with (security_invoker = true) as
select
  b.id as batch_id,
  b.job_id,
  j.title as job_title,
  b.file_count,
  b.status,
  b.created_at,
  b.completed_at,
  count(c.id)::integer as total_registered,
  count(c.id) filter (where c.parse_status = 'queued')::integer as queued_count,
  count(c.id) filter (where c.parse_status = 'parsing')::integer as parsing_count,
  count(c.id) filter (where c.parse_status = 'parsed')::integer as parsed_count,
  count(c.id) filter (where c.parse_status = 'failed')::integer as failed_count
from app.cv_batches b
join core.jobs j on j.id = b.job_id
left join app.cvs c on c.batch_id = b.id
where app.jwt_role() = 'hr'
  and app.is_active_user()
group by b.id, b.job_id, j.title, b.file_count, b.status, b.created_at, b.completed_at;

comment on view api.v_hr_cv_batches is
  'Danh sách lô CV của công ty HR (S6-T03). security_invoker: RLS app.cv_batches/app.cvs cô lập theo org_id.';
revoke all on api.v_hr_cv_batches from public, anon;
grant select on api.v_hr_cv_batches to authenticated;

-- 2. Tiến độ chi tiết từng file theo batch (KHÔNG trả storage_path) ---------------------
create or replace view api.v_hr_cv_batch_progress
with (security_invoker = true) as
select
  b.id as batch_id,
  b.job_id,
  b.file_count as batch_file_count,
  b.status as batch_status,
  b.created_at as batch_created_at,
  b.completed_at as batch_completed_at,
  c.id as cv_id,
  coalesce(c.candidate_label, c.original_name, 'CV ứng viên') as display_name,
  c.size_bytes,
  c.parse_status,
  c.parse_error,
  c.created_at,
  c.parse_started_at,
  count(c.id) over (partition by b.id)::integer as total_files,
  count(c.id) filter (where c.parse_status = 'queued') over (partition by b.id)::integer as queued_count,
  count(c.id) filter (where c.parse_status = 'parsing') over (partition by b.id)::integer as parsing_count,
  count(c.id) filter (where c.parse_status = 'parsed') over (partition by b.id)::integer as parsed_count,
  count(c.id) filter (where c.parse_status = 'failed') over (partition by b.id)::integer as failed_count
from app.cv_batches b
left join app.cvs c on c.batch_id = b.id
where app.jwt_role() = 'hr'
  and app.is_active_user();

comment on view api.v_hr_cv_batch_progress is
  'Tiến độ xử lý từng file trong lô CV của HR (S6-T03). Không chứa storage_path nội bộ; RLS cô lập theo org_id.';
revoke all on api.v_hr_cv_batch_progress from public, anon;
grant select on api.v_hr_cv_batch_progress to authenticated;

-- 3. Thử xử lý lại một file failed trong lô ---------------------------------------------
create or replace function api.hr_retry_batch_cv(p_cv_id uuid)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid      uuid := auth.uid();
  v_org      uuid := app.jwt_org();
  v_batch_id uuid;
  v_status   text;
  v_sha      text;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_cv_id is null then
    raise exception 'cv_id is required' using errcode = '22023';
  end if;

  select c.batch_id, c.parse_status, encode(c.file_sha256, 'hex')
    into v_batch_id, v_status, v_sha
    from app.cvs c
   where c.id = p_cv_id and c.org_id = v_org and c.batch_id is not null
   for update;

  if v_batch_id is null then
    raise exception 'cv not found' using errcode = 'P0002';
  end if;

  if v_status <> 'failed' then
    raise exception 'only failed cv can be retried' using errcode = '55000';
  end if;

  update app.cvs
     set parse_status = 'queued',
         parse_error = null,
         parse_started_at = null
   where id = p_cv_id;

  update app.cv_batches
     set status = 'processing',
         completed_at = null
   where id = v_batch_id;

  if exists (
    select 1 from pg_proc p
    join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'pgmq' and p.proname = 'send'
  ) and exists (
    select 1 from information_schema.tables
    where table_schema = 'pgmq' and table_name = 'q_cv_parse'
  ) then
    execute 'select pgmq.send($1, $2)'
      using 'cv_parse', jsonb_build_object(
        'batch_id', v_batch_id,
        'cv_id', p_cv_id,
        'file_sha256', v_sha,
        'pipeline_version', 'cv-parser-v1'
      );
  end if;

  return jsonb_build_object(
    'id', p_cv_id,
    'batch_id', v_batch_id,
    'parse_status', 'queued'
  );
end $$;

comment on function api.hr_retry_batch_cv(uuid) is
  'HR gửi xử lý lại một CV lỗi (failed) thuộc lô của công ty mình (S6-T03). '
  'Lỗi: 42501 không phải HR, P0002 không thấy CV công ty mình, 55000 CV không ở trạng thái failed.';
revoke all on function api.hr_retry_batch_cv(uuid) from public, anon;
grant execute on function api.hr_retry_batch_cv(uuid) to authenticated;

notify pgrst, 'reload schema';
