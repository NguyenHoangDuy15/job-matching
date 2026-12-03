-- =====================================================================================
--  Migration 0044 — Quản trị người dùng: view v_admin_users, siết RPC đổi role & khóa
--  tài khoản, thu hồi phiên auth.sessions / refresh_tokens (S7-T01, US-31)
--    1. app.revoke_user_sessions(user_id): xóa auth.sessions & auth.refresh_tokens (nếu có).
--    2. app.admin_last_sign_in_at(user_id): chỉ admin hoạt động đọc được last_sign_in_at từ auth.users.
--    3. api.v_admin_users & api.v_admin_organizations (security_invoker = true): chỉ admin hoạt động thấy.
--    4. Cứng hóa api.admin_set_role: kiểm user tồn tại (P0002), HR bắt buộc có org_id hợp lệ,
--       chặn hạ quyền admin hoạt động cuối cùng, thu hồi phiên auth.sessions khi đổi vai trò,
--       ghi audit_log có trước/sau (không PII thừa).
--    5. Cứng hóa api.admin_set_account_status: kiểm user tồn tại (P0002), khóa bắt buộc có lý do
--       (≤ 500 ký tự), chặn tự khóa hoặc khóa admin hoạt động cuối cùng, thu hồi phiên khi khóa,
--       mở khóa không khôi phục phiên cũ, ghi audit_log có trước/sau.
--  Chạy lại nhiều lần được. Cần 0001, 0023.
-- =====================================================================================

-- 1. Thu hồi toàn bộ phiên đăng nhập của user (chỉ gọi nội bộ từ hàm security definer) --
create or replace function app.revoke_user_sessions(p_user uuid)
returns void
language plpgsql security definer set search_path = '' as $$
begin
  if p_user is null then
    return;
  end if;

  if exists (
    select 1 from information_schema.tables
     where table_schema = 'auth' and table_name = 'sessions'
  ) then
    execute 'delete from auth.sessions where user_id = $1' using p_user;
  end if;

  if exists (
    select 1 from information_schema.tables
     where table_schema = 'auth' and table_name = 'refresh_tokens'
  ) then
    execute 'delete from auth.refresh_tokens where user_id = $1' using p_user::text;
  end if;
end $$;

comment on function app.revoke_user_sessions(uuid) is
  'Thu hồi toàn bộ phiên đăng nhập (auth.sessions & auth.refresh_tokens) khi khóa hoặc đổi vai trò (S7-T01).';
revoke all on function app.revoke_user_sessions(uuid) from public, anon, authenticated;

-- 2. Đọc last_sign_in_at từ auth.users chỉ dành cho admin đang hoạt động ----------------
create or replace function app.admin_last_sign_in_at(p_user uuid)
returns timestamptz
language plpgsql stable security definer set search_path = '' as $$
declare
  v_ts timestamptz;
begin
  if app.jwt_role() <> 'admin' or not app.is_active_user() then
    return null;
  end if;
  select u.last_sign_in_at into v_ts
    from auth.users u
   where u.id = p_user;
  return v_ts;
end $$;

comment on function app.admin_last_sign_in_at(uuid) is
  'Trả last_sign_in_at của user từ auth.users cho view quản trị; người không phải admin nhận null (S7-T01).';
revoke all on function app.admin_last_sign_in_at(uuid) from public, anon;
grant execute on function app.admin_last_sign_in_at(uuid) to authenticated;

-- 3. View quản trị người dùng & danh sách công ty (security_invoker = true) -------------
create index if not exists profiles_email_lower_idx
  on app.profiles (lower(email::text));

create or replace view api.v_admin_users
with (security_invoker = true) as
select
  p.user_id,
  p.email::text as email,
  p.full_name,
  p.role,
  p.status,
  p.org_id,
  o.name as org_name,
  p.locked_reason,
  coalesce(app.admin_last_sign_in_at(p.user_id), p.last_login_at) as last_sign_in_at,
  p.created_at,
  p.updated_at
from app.profiles p
left join app.organizations o on o.id = p.org_id
where app.jwt_role() = 'admin' and app.is_active_user();

comment on view api.v_admin_users is
  'Danh sách người dùng cho trang /admin/nguoi-dung (S7-T01). Chỉ admin đang hoạt động thấy dòng; '
  'seeker/HR/admin bị khóa nhận 0 dòng.';
revoke all on api.v_admin_users from public, anon;
grant select on api.v_admin_users to authenticated;

create or replace view api.v_admin_organizations
with (security_invoker = true) as
select
  o.id,
  o.name,
  o.email_domain::text as email_domain,
  o.created_at
from app.organizations o
where app.jwt_role() = 'admin' and app.is_active_user();

comment on view api.v_admin_organizations is
  'Danh sách công ty để admin chọn khi chuyển vai trò người dùng sang HR (S7-T01).';
revoke all on api.v_admin_organizations from public, anon;
grant select on api.v_admin_organizations to authenticated;

-- 4. Cứng hóa api.admin_set_role (kiểm org, bảo vệ admin cuối, thu hồi phiên) -----------
create or replace function api.admin_set_role(
  p_user uuid,
  p_role app.app_role,
  p_org  uuid default null
)
returns void
language plpgsql security definer set search_path = '' as $$
declare
  v_old          record;
  v_next_org     uuid;
  v_next_status  app.account_status;
  v_other_admins integer;
begin
  if app.jwt_role() <> 'admin' or not app.is_active_user() then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_user is null or p_role is null then
    raise exception 'user_id and role are required' using errcode = '22023';
  end if;

  select role, status, org_id
    into v_old
    from app.profiles
   where user_id = p_user
   for update;

  if not found then
    raise exception 'user not found' using errcode = 'P0002';
  end if;

  if p_role = 'hr' then
    v_next_org := coalesce(p_org, v_old.org_id);
    if v_next_org is null then
      raise exception 'hr role requires organization' using errcode = '22023';
    end if;
    if not exists (select 1 from app.organizations where id = v_next_org) then
      raise exception 'organization not found' using errcode = '22023';
    end if;
  else
    v_next_org := null;
  end if;

  if v_old.role = 'admin' and p_role <> 'admin' then
    select count(*) into v_other_admins
      from app.profiles
     where role = 'admin'
       and status = 'active'
       and user_id <> p_user;
    if v_other_admins = 0 then
      raise exception 'cannot demote last active admin' using errcode = '22023';
    end if;
  end if;

  v_next_status := case
    when v_old.status = 'pending_hr' and p_role = 'hr' then 'active'::app.account_status
    else v_old.status
  end;

  update app.profiles
     set role       = p_role,
         org_id     = v_next_org,
         status     = v_next_status,
         updated_at = now()
   where user_id = p_user;

  -- Thu hồi toàn bộ phiên để JWT cũ (chứa user_role/org_id cũ) không còn hiệu lực
  perform app.revoke_user_sessions(p_user);

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (
    auth.uid(),
    'admin',
    'role_changed',
    'profile',
    p_user::text,
    jsonb_build_object(
      'old_role',   v_old.role,
      'new_role',   p_role,
      'old_org_id', v_old.org_id,
      'new_org_id', v_next_org
    )
  );
end $$;

comment on function api.admin_set_role(uuid, app.app_role, uuid) is
  'Admin đổi vai trò người dùng; HR bắt buộc có tổ chức hợp lệ, chặn hạ quyền admin cuối, '
  'thu hồi phiên đăng nhập và ghi audit_log (S7-T01).';
revoke all on function api.admin_set_role(uuid, app.app_role, uuid) from public, anon;
grant execute on function api.admin_set_role(uuid, app.app_role, uuid) to authenticated;

-- 5. Cứng hóa api.admin_set_account_status (lý do khóa, bảo vệ admin cuối, thu hồi phiên)
create or replace function api.admin_set_account_status(
  p_user   uuid,
  p_status app.account_status,
  p_reason text default null
)
returns void
language plpgsql security definer set search_path = '' as $$
declare
  v_old          record;
  v_reason       text;
  v_other_admins integer;
begin
  if app.jwt_role() <> 'admin' or not app.is_active_user() then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_user is null or p_status is null then
    raise exception 'user_id and status are required' using errcode = '22023';
  end if;

  if p_user = auth.uid() and p_status = 'locked' then
    raise exception 'admin cannot lock own account' using errcode = '22023';
  end if;

  v_reason := nullif(btrim(coalesce(p_reason, '')), '');
  if p_status = 'locked' and v_reason is null then
    raise exception 'lock reason is required' using errcode = '22023';
  end if;
  if v_reason is not null and char_length(v_reason) > 500 then
    raise exception 'reason too long' using errcode = '22023';
  end if;

  select role, status, locked_reason
    into v_old
    from app.profiles
   where user_id = p_user
   for update;

  if not found then
    raise exception 'user not found' using errcode = 'P0002';
  end if;

  if v_old.role = 'admin' and v_old.status = 'active' and p_status <> 'active' then
    select count(*) into v_other_admins
      from app.profiles
     where role = 'admin'
       and status = 'active'
       and user_id <> p_user;
    if v_other_admins = 0 then
      raise exception 'cannot lock last active admin' using errcode = '22023';
    end if;
  end if;

  update app.profiles
     set status        = p_status,
         locked_reason = case when p_status = 'locked' then v_reason else null end,
         updated_at    = now()
   where user_id = p_user;

  if p_status = 'locked' then
    perform app.revoke_user_sessions(p_user);
  end if;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (
    auth.uid(),
    'admin',
    'status_changed',
    'profile',
    p_user::text,
    jsonb_build_object(
      'old_status', v_old.status,
      'new_status', p_status,
      'reason',     v_reason
    )
  );
end $$;

comment on function api.admin_set_account_status(uuid, app.account_status, text) is
  'Admin khóa/mở tài khoản; khóa bắt buộc lý do (≤ 500 ký tự), thu hồi auth.sessions, '
  'chặn tự khóa hoặc khóa admin cuối và ghi audit_log (S7-T01).';
revoke all on function api.admin_set_account_status(uuid, app.account_status, text) from public, anon;
grant execute on function api.admin_set_account_status(uuid, app.account_status, text) to authenticated;

notify pgrst, 'reload schema';
