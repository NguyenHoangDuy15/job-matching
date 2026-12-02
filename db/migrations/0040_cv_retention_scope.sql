-- =====================================================================================
--  Migration 0040 — Sửa phạm vi retention CV của S6-T08 (US-24)
--  0039 bỏ mất điều kiện của 0015: retention 30 ngày chỉ áp dụng cho CV ứng viên do HR tải
--  (org_id có, owner_user_id null). CV người tìm việc tự tải (u/{uid}/...) không bị xóa tự động.
--    1. app.list_expired_cvs_for_cleanup : chỉ chọn CV ứng viên của công ty (owner_user_id null).
--    2. app.complete_cv_retention_delete : chặn lại lần nữa ở bước xóa dòng DB.
--    3. Dọn message của CV người tìm việc lỡ được đẩy vào hàng đợi cv_delete trong lúc 0039 chạy.
--  Chạy lại nhiều lần được. Cần 0039.
-- =====================================================================================

-- 1. Chỉ chọn CV ứng viên do HR tải ----------------------------------------------------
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
   where c.owner_user_id is null            -- chỉ CV ứng viên do HR tải (như 0015)
     and c.org_id is not null
     and c.keep = false
     and c.delete_after is not null
     and c.delete_after < current_date
   order by c.delete_after asc, c.created_at asc
   limit greatest(1, least(coalesce(p_limit, 200), 1000))
   for update skip locked;
$$;

comment on function app.list_expired_cvs_for_cleanup(integer) is
  'Chọn CV ứng viên do HR tải đã hết hạn (owner_user_id null, keep = false, delete_after < current_date) '
  'bằng FOR UPDATE SKIP LOCKED (S6-T08, phạm vi sửa ở 0040).';
revoke all on function app.list_expired_cvs_for_cleanup(integer) from public, anon, authenticated;

-- 2. Bước xóa dòng DB cũng chỉ nhận CV ứng viên của công ty ----------------------------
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
     and owner_user_id is null
     and org_id is not null
     and keep = false
     and delete_after is not null
     and delete_after < current_date
  returning id into v_deleted;

  if v_deleted is null then
    return false;
  end if;

  insert into app.audit_log (action, entity, entity_id, detail)
  values ('cv_retention_deleted', 'cv', v_deleted::text,
          jsonb_build_object('source', 'cv_delete_worker'));

  return true;
end $$;

comment on function app.complete_cv_retention_delete(uuid, text) is
  'Cleanup worker gọi sau khi Storage API xác nhận đã xóa object (hoặc 404). Chỉ xóa CV ứng viên do HR tải, '
  'kiểm lại keep = false và delete_after < current_date, idempotent (S6-T08, phạm vi sửa ở 0040).';
revoke all on function app.complete_cv_retention_delete(uuid, text) from public, anon, authenticated;

-- 3. Bỏ message CV người tìm việc đã lỡ nằm trong hàng đợi ------------------------------
do $$ begin
  if exists (
    select 1 from information_schema.tables
     where table_schema = 'pgmq' and table_name = 'q_cv_delete'
  ) then
    execute $q$
      delete from pgmq.q_cv_delete
       where nullif(message ->> 'owner_user_id', '') is not null
          or nullif(message ->> 'org_id', '') is null
    $q$;
  end if;
end $$;
