-- =====================================================================================
--  Migration 0039 — Retention CV an toàn với Storage cleanup và bật/tắt keep (S6-T08)
--    1. Hàng đợi pgmq 'cv_delete' (chỉ tạo khi Postgres có extension pgmq như Supabase;
--       CI Postgres 16 trống tự bỏ qua an toàn). Không cấp quyền pgmq cho trình duyệt.
--    2. app.list_expired_cvs_for_cleanup(limit): chọn CV keep = false AND delete_after < current_date
--       bằng FOR UPDATE SKIP LOCKED (loại bỏ hoàn toàn CV keep = true).
--    3. app.enqueue_expired_cvs(limit): đẩy CV hết hạn vào queue pgmq 'cv_delete' (tránh đẩy trùng
--       khi message còn nằm trong queue), ghi audit tổng hợp không chứa PII.
--    4. Cập nhật lịch pg_cron 'purge-expired-cvs' gọi app.enqueue_expired_cvs() thay vì xóa thẳng DB.
--    5. app.complete_cv_retention_delete(cv_id, storage_path): worker gọi SAU KHI đã xóa object
--       trên Storage (hoặc Storage trả 404); kiểm lại keep = false AND delete_after < current_date,
--       idempotent khi chạy lặp.
--    6. api.hr_set_cv_keep(cv_id, keep): HR bật/tắt giữ lại CV thuộc công ty mình.
--  Chạy lại nhiều lần được. Cần 0001, 0015, 0033, 0034.
-- =====================================================================================

-- 1. Extension pgmq và hàng đợi cv_delete ----------------------------------------------
do $$ begin
  if exists (select 1 from pg_available_extensions where name = 'pgmq') then
    create extension if not exists pgmq;
    if not exists (
      select 1 from information_schema.tables
       where table_schema = 'pgmq' and table_name = 'q_cv_delete'
    ) then
      execute 'select pgmq.create(''cv_delete'')';
    end if;
    execute 'revoke all on schema pgmq from public, anon, authenticated';
  end if;
end $$;

-- 2. Chọn danh sách CV hết hạn cần dọn (FOR UPDATE SKIP LOCKED, bỏ qua keep = true) -----
create or replace function app.list_expired_cvs_for_cleanup(p_limit integer default 200)
returns table (
  cv_id         uuid,
  org_id        uuid,
  owner_user_id uuid,
  storage_path  text,
  delete_after  date
)
language sql set search_path = '' as $$
  select c.id, c.org_id, c.owner_user_id, c.storage_path, c.delete_after
    from app.cvs c
   where c.keep = false
     and c.delete_after is not null
     and c.delete_after < current_date
   order by c.delete_after asc, c.created_at asc
   limit greatest(1, least(coalesce(p_limit, 200), 1000))
   for update skip locked;
$$;

comment on function app.list_expired_cvs_for_cleanup(integer) is
  'Chọn CV hết hạn (keep = false AND delete_after < current_date) bằng FOR UPDATE SKIP LOCKED (S6-T08).';
revoke all on function app.list_expired_cvs_for_cleanup(integer) from public, anon, authenticated;

-- 3. Đẩy CV hết hạn vào hàng đợi pgmq cv_delete (không xóa thẳng app.cvs) ---------------
create or replace function app.enqueue_expired_cvs(p_limit integer default 200)
returns integer
language plpgsql set search_path = '' as $$
declare
  v_has_queue boolean;
  v_rec       record;
  v_count     integer := 0;
  v_in_queue  boolean;
begin
  select exists (
    select 1 from information_schema.tables
     where table_schema = 'pgmq' and table_name = 'q_cv_delete'
  ) into v_has_queue;

  for v_rec in
    select * from app.list_expired_cvs_for_cleanup(p_limit)
  loop
    if v_has_queue then
      execute $q$
        select exists (
          select 1 from pgmq.q_cv_delete
           where message ->> 'cv_id' = $1
        )
      $q$ into v_in_queue using v_rec.cv_id::text;

      if v_in_queue then
        continue;
      end if;

      execute $q$
        select pgmq.send(
          'cv_delete',
          jsonb_build_object(
            'cv_id',         $1,
            'org_id',        $2,
            'owner_user_id', $3,
            'bucket',        'cvs',
            'storage_path',  $4,
            'delete_after',  $5
          )
        )
      $q$ using v_rec.cv_id::text,
                v_rec.org_id::text,
                v_rec.owner_user_id::text,
                v_rec.storage_path,
                v_rec.delete_after::text;
    end if;
    v_count := v_count + 1;
  end loop;

  if v_count > 0 then
    insert into app.audit_log (actor_role, action, entity, entity_id, detail)
    values ('system', 'cv_cleanup_enqueued', 'cv_retention', 'cv_delete',
            jsonb_build_object('enqueued', v_count));
  end if;

  return v_count;
end $$;

comment on function app.enqueue_expired_cvs(integer) is
  'pg_cron gọi hằng ngày: khóa FOR UPDATE SKIP LOCKED các CV hết hạn (keep = false) và đẩy vào pgmq cv_delete (S6-T08).';
revoke all on function app.enqueue_expired_cvs(integer) from public, anon, authenticated;

-- 4. Cập nhật lịch pg_cron purge-expired-cvs sang enqueue an toàn -----------------------
do $$
declare
  v_jobid bigint;
begin
  if exists (select 1 from pg_extension where extname = 'pg_cron') then
    select jobid into v_jobid from cron.job where jobname = 'purge-expired-cvs' limit 1;
    if v_jobid is not null then
      perform cron.unschedule(v_jobid);
    end if;
    perform cron.schedule('purge-expired-cvs', '30 3 * * *', $cron$ select app.enqueue_expired_cvs() $cron$);
  end if;
end $$;

-- 5. Worker xóa dòng app.cvs SAU KHI Storage API đã xóa xong object (idempotent) --------
create or replace function app.complete_cv_retention_delete(
  p_cv_id        uuid,
  p_storage_path text
)
returns boolean
language plpgsql set search_path = '' as $$
declare
  v_deleted uuid;
begin
  if p_cv_id is null or nullif(btrim(coalesce(p_storage_path, '')), '') is null then
    return false;
  end if;

  delete from app.cvs
   where id = p_cv_id
     and storage_path = p_storage_path
     and keep = false
     and delete_after is not null
     and delete_after < current_date
  returning id into v_deleted;

  if v_deleted is null then
    return false;
  end if;

  insert into app.audit_log (actor_role, action, entity, entity_id, detail)
  values ('system', 'cv_retention_deleted', 'cv', v_deleted::text,
          jsonb_build_object('source', 'cv_delete_worker'));

  return true;
end $$;

comment on function app.complete_cv_retention_delete(uuid, text) is
  'Cleanup worker gọi sau khi Storage API xác nhận đã xóa object (hoặc 404). Kiểm lại keep = false, idempotent (S6-T08).';
revoke all on function app.complete_cv_retention_delete(uuid, text) from public, anon, authenticated;

-- 6. HR bật/tắt giữ lại CV (keep = true không bị xóa tự động sau 30 ngày) ---------------
create or replace function api.hr_set_cv_keep(
  p_cv_id uuid,
  p_keep  boolean
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid          uuid := auth.uid();
  v_org          uuid := app.jwt_org();
  v_job_id       bigint;
  v_keep         boolean;
  v_delete_after date;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_cv_id is null or p_keep is null then
    raise exception 'cv_id and keep are required' using errcode = '22023';
  end if;

  update app.cvs
     set keep = p_keep
   where id = p_cv_id
     and org_id = v_org
  returning job_id, keep, delete_after
    into v_job_id, v_keep, v_delete_after;

  if not found then
    raise exception 'cv not found' using errcode = 'P0002';
  end if;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (v_uid, 'hr', 'hr_cv_keep_updated', 'cv', p_cv_id::text,
          jsonb_build_object('keep', v_keep));

  return jsonb_build_object(
    'cv_id',        p_cv_id,
    'job_id',       v_job_id,
    'keep',         v_keep,
    'delete_after', v_delete_after
  );
end $$;

comment on function api.hr_set_cv_keep(uuid, boolean) is
  'HR bật/tắt giữ lại CV (keep = true tránh tự xóa sau 30 ngày) cho CV thuộc công ty mình (S6-T08).';
revoke all on function api.hr_set_cv_keep(uuid, boolean) from public, anon;
grant execute on function api.hr_set_cv_keep(uuid, boolean) to authenticated;

notify pgrst, 'reload schema';
