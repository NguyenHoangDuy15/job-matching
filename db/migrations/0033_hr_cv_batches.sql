-- =====================================================================================
--  Migration 0033 — Lô CV ứng viên do HR tải lên (S6-T01, US-24)
--    1. app.cv_batches         : gom tối đa 50 CV ứng viên theo (org_id, job_id).
--                                RLS cô lập theo org_id = app.jwt_org() và core.can_read_job(job_id).
--    2. app.cvs.batch_id       : gắn từng CV vào lô, kèm index (batch_id, parse_status).
--    3. api.hr_create_cv_batch : kiểm HR/công ty/JD, giới hạn 1–50, tạo lô trạng thái uploading.
--    4. api.hr_register_batch_cv: kiểm storage_path khớp o/{org_id}/{job_id}/{cv_id}.{pdf|docx},
--                                kiểm object đã tồn tại trong bucket cvs, chống trùng (job_id, file_sha256),
--                                tạo app.cvs(parse_status = 'queued', delete_after = +30 ngày),
--                                và enqueue pgmq('cv_parse') nếu hàng đợi đã được bật (S6-T02).
--
--  Mã lỗi:
--    42501  không phải HR đang hoạt động hoặc chưa gắn công ty
--    22023  file_count ngoài 1–50, storage_path / sha256 / mime / size_bytes sai
--    23514  thiếu consent hoặc phiên bản điều khoản hết hiệu lực
--    23505  trùng nội dung CV (file_sha256) trong cùng JD
--    53400  lô đã đạt giới hạn file_count (hoặc tối đa 50)
--    55000  chưa thấy file trong Storage trước khi đăng ký
--    P0002  không thấy JD hoặc lô thuộc công ty khác
--  Chạy lại nhiều lần được. Cần 0001, 0008, 0010.
-- =====================================================================================

-- 1. Bảng lô CV -------------------------------------------------------------------------
create table if not exists app.cv_batches (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references app.organizations on delete cascade,
  job_id       bigint not null references core.jobs on delete cascade,
  created_by   uuid not null references auth.users on delete cascade,
  file_count   smallint not null check (file_count between 1 and 50),
  status       text not null default 'uploading'
               check (status in ('uploading', 'processing', 'completed', 'completed_with_errors')),
  created_at   timestamptz not null default now(),
  completed_at timestamptz
);
create index if not exists cv_batches_org_job_idx
  on app.cv_batches (org_id, job_id, created_at desc);

alter table app.cv_batches enable row level security;
drop policy if exists cv_batches_hr on app.cv_batches;
create policy cv_batches_hr on app.cv_batches for all to authenticated
  using ((select app.is_active_user())
         and org_id = (select app.jwt_org())
         and (select app.jwt_role()) = 'hr'
         and (select core.can_read_job(job_id)))
  with check ((select app.is_active_user())
         and org_id = (select app.jwt_org())
         and (select app.jwt_role()) = 'hr'
         and (select core.can_read_job(job_id)));

revoke all on app.cv_batches from public, anon;
grant select, insert, update on app.cv_batches to authenticated;

-- 2. Gắn batch_id vào app.cvs -----------------------------------------------------------
alter table app.cvs
  add column if not exists batch_id uuid references app.cv_batches on delete set null;

create index if not exists cvs_batch_status_idx
  on app.cvs (batch_id, parse_status)
  where batch_id is not null;

-- 3. Tạo lô CV --------------------------------------------------------------------------
create or replace function api.hr_create_cv_batch(
  p_job_id     bigint,
  p_file_count integer
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid   uuid := auth.uid();
  v_org   uuid := app.jwt_org();
  v_batch uuid;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_file_count is null or p_file_count < 1 or p_file_count > 50 then
    raise exception 'file_count must be between 1 and 50' using errcode = '22023';
  end if;

  if not exists (
    select 1 from core.jobs j
     where j.id = p_job_id and j.origin = 'hr' and j.org_id = v_org
  ) then
    raise exception 'job not found' using errcode = 'P0002';
  end if;

  insert into app.cv_batches (org_id, job_id, created_by, file_count, status)
  values (v_org, p_job_id, v_uid, p_file_count::smallint, 'uploading')
  returning id into v_batch;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (v_uid, 'hr', 'hr_batch_created', 'cv_batch', v_batch::text,
          jsonb_build_object('job_id', p_job_id, 'file_count', p_file_count));

  return jsonb_build_object(
    'id', v_batch,
    'org_id', v_org,
    'job_id', p_job_id,
    'file_count', p_file_count,
    'status', 'uploading'
  );
end $$;

comment on function api.hr_create_cv_batch(bigint, integer) is
  'HR tạo lô tải tối đa 50 CV cho một JD của công ty mình (S6-T01). '
  'Lỗi: 42501 không phải HR, 22023 số file sai, P0002 không thấy JD của công ty.';
revoke all on function api.hr_create_cv_batch(bigint, integer) from public, anon;
grant execute on function api.hr_create_cv_batch(bigint, integer) to authenticated;

-- 4. Đăng ký từng CV trong lô sau khi đã tải file lên Storage ---------------------------
create or replace function api.hr_register_batch_cv(
  p_batch_id        uuid,
  p_cv_id           uuid,
  p_storage_path    text,
  p_file_sha256     text,
  p_mime            text,
  p_size_bytes      integer,
  p_label           text,
  p_consent_version text default null
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid        uuid := auth.uid();
  v_org        uuid := app.jwt_org();
  v_job_id     bigint;
  v_limit      smallint;
  v_existing   integer;
  v_ext        text;
  v_clean_name text;
  v_label      text;
  v_sha        text := lower(coalesce(p_file_sha256, ''));
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_batch_id is null or p_cv_id is null then
    raise exception 'batch_id and cv_id are required' using errcode = '22023';
  end if;

  select b.job_id, b.file_count
    into v_job_id, v_limit
    from app.cv_batches b
   where b.id = p_batch_id and b.org_id = v_org
   for update;

  if v_job_id is null then
    raise exception 'batch not found' using errcode = 'P0002';
  end if;

  if p_consent_version is null or btrim(p_consent_version) = '' then
    raise exception 'Cần xác nhận đồng ý xử lý CV trước khi tải lên' using errcode = '23514';
  end if;

  if p_mime = 'application/pdf' then
    v_ext := 'pdf';
  elsif p_mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' then
    v_ext := 'docx';
  else
    raise exception 'unsupported mime' using errcode = '22023';
  end if;

  if p_size_bytes is null or p_size_bytes < 1 or p_size_bytes > 5 * 1024 * 1024 then
    raise exception 'invalid size_bytes' using errcode = '22023';
  end if;

  if v_sha !~ '^[0-9a-f]{64}$' then
    raise exception 'invalid file_sha256' using errcode = '22023';
  end if;

  -- Bắt buộc đường dẫn theo org_id từ JWT + job_id của batch; client không tự chọn org_id
  if p_storage_path is null
     or p_storage_path <> ('o/' || v_org::text || '/' || v_job_id::text || '/' || p_cv_id::text || '.' || v_ext) then
    raise exception 'invalid storage_path' using errcode = '22023';
  end if;

  -- Chỉ tạo app.cvs và enqueue sau khi object Storage đã tồn tại
  if not exists (
    select 1 from storage.objects o
     where o.bucket_id = 'cvs' and o.name = p_storage_path
  ) then
    raise exception 'storage object not found' using errcode = '55000';
  end if;

  select count(*) into v_existing from app.cvs c where c.batch_id = p_batch_id;
  if v_existing >= least(v_limit, 50) then
    raise exception 'batch file limit reached' using errcode = '53400';
  end if;

  v_clean_name := nullif(btrim(regexp_replace(coalesce(p_label, ''), '^.*[/\\]', '')), '');
  v_clean_name := left(v_clean_name, 255);
  v_label      := left(v_clean_name, 120);

  insert into app.cvs (
    id, org_id, job_id, batch_id, uploaded_by,
    candidate_label, original_name, storage_path, file_sha256,
    mime, size_bytes, parse_status, delete_after, consent_version
  )
  values (
    p_cv_id, v_org, v_job_id, p_batch_id, v_uid,
    v_label, v_clean_name, p_storage_path, decode(v_sha, 'hex'),
    p_mime, p_size_bytes, 'queued', current_date + 30, btrim(p_consent_version)
  );

  update app.cv_batches
     set status = 'processing'
   where id = p_batch_id and status = 'uploading';

  -- Enqueue pgmq('cv_parse') khi S6-T02 đã khởi tạo hàng đợi; bỏ qua an toàn nếu chưa bật pgmq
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
        'batch_id', p_batch_id,
        'cv_id', p_cv_id,
        'file_sha256', v_sha,
        'pipeline_version', 'cv-parser-v1'
      );
  end if;

  return jsonb_build_object(
    'id', p_cv_id,
    'batch_id', p_batch_id,
    'job_id', v_job_id,
    'parse_status', 'queued'
  );
end $$;

comment on function api.hr_register_batch_cv(uuid, uuid, text, text, text, integer, text, text) is
  'HR đăng ký một CV trong lô sau khi đã tải lên bucket cvs (S6-T01). '
  'Chống trùng (job_id, file_sha256) qua cvs_dedup_file_idx (23505), đặt queued + delete_after +30 ngày. '
  'Lỗi: 42501 không phải HR, P0002 không thấy lô, 22023 tham số/path sai, 23514 thiếu consent, 55000 thiếu object Storage, 53400 vượt giới hạn lô.';
revoke all on function api.hr_register_batch_cv(uuid, uuid, text, text, text, integer, text, text) from public, anon;
grant execute on function api.hr_register_batch_cv(uuid, uuid, text, text, text, integer, text, text) to authenticated;

-- PostgREST đọc lại schema để thấy RPC mới ngay
notify pgrst, 'reload schema';
