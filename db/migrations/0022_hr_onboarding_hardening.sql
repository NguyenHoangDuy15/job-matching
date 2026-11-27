-- =====================================================================================
--  Migration 0022 — Vá luồng đăng ký HR và cô lập dữ liệu theo công ty (S5-T01, US-22)
--  Bảng app.organizations, app.hr_requests, core.jobs.origin/org_id và RLS theo org đã có
--  từ 0001. Migration này vá các lỗ còn hở:
--    1. hr_requests_one_pending : mỗi user chỉ có tối đa một yêu cầu đang chờ duyệt.
--    2. api.request_hr_account  : từ chối khi đã là HR hoặc đang có yêu cầu chờ duyệt.
--    3. api.admin_review_hr_request : chỉ duyệt được yêu cầu đang pending (không duyệt lại,
--                                     không đảo kết quả).
--    4. Bỏ quyền insert/update trực tiếp trên app.hr_requests: chỉ ghi qua 2 RPC trên.
--    5. Trigger app.profiles_guard_privileged: user tự gọi update không đổi được role,
--       status, org_id (lớp chặn thứ hai, bên cạnh column grant của 0001).
--    6. api.v_admin_hr_requests : danh sách yêu cầu kèm email / họ tên người gửi, chỉ admin.
--
--  Mã lỗi (web dịch sang tiếng Việt theo errcode / message):
--    42501  chưa đăng nhập / tài khoản bị khóa / không phải admin / tự đổi quyền
--    22023  thiếu tên công ty hoặc email công việc
--    P0002  không thấy yêu cầu
--    P0001  HR_ALREADY_HR               đã là tài khoản HR
--           HR_REQUEST_PENDING          đang có yêu cầu chờ duyệt
--           HR_REQUEST_ALREADY_REVIEWED yêu cầu đã được duyệt / từ chối trước đó
--  Chạy lại nhiều lần được. Cần 0001.
-- =====================================================================================

-- 1. Mỗi user một yêu cầu pending -------------------------------------------------------
create unique index if not exists hr_requests_one_pending
  on app.hr_requests (user_id) where status = 'pending';

-- 2. Gửi yêu cầu làm HR ------------------------------------------------------------------
create or replace function api.request_hr_account(
  p_company_name text,
  p_website      text,
  p_work_email   text,
  p_position     text default null
)
returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  v_uid    uuid := auth.uid();
  v_role   app.app_role;
  v_req_id bigint;
begin
  if v_uid is null or not app.is_active_user() then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  select p.role into v_role from app.profiles p where p.user_id = v_uid;
  if v_role = 'hr' then
    raise exception 'HR_ALREADY_HR' using errcode = 'P0001';
  end if;

  if exists (select 1 from app.hr_requests r where r.user_id = v_uid and r.status = 'pending') then
    raise exception 'HR_REQUEST_PENDING' using errcode = 'P0001';
  end if;

  if nullif(trim(coalesce(p_company_name, '')), '') is null
     or nullif(trim(coalesce(p_work_email, '')), '') is null then
    raise exception 'company_name and work_email are required' using errcode = '22023';
  end if;

  begin
    insert into app.hr_requests (user_id, company_name, website, work_email, position, status)
    values (v_uid, trim(p_company_name), nullif(trim(p_website), ''), trim(p_work_email),
            nullif(trim(p_position), ''), 'pending')
    returning id into v_req_id;
  exception when unique_violation then
    -- hai lần gửi cùng lúc: index hr_requests_one_pending chặn lần thứ hai
    raise exception 'HR_REQUEST_PENDING' using errcode = 'P0001';
  end;

  update app.profiles
     set status = case when role = 'seeker' then 'pending_hr'::app.account_status else status end,
         updated_at = now()
   where user_id = v_uid;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (v_uid, app.jwt_role(), 'hr_requested', 'hr_request', v_req_id::text,
          jsonb_build_object('company_name', p_company_name, 'work_email', p_work_email));

  return v_req_id;
end $$;

-- 3. Admin duyệt / từ chối ---------------------------------------------------------------
-- Trả org_id được gán khi duyệt, null khi từ chối.
create or replace function api.admin_review_hr_request(
  p_request_id bigint,
  p_approve    boolean,
  p_note       text default null
)
returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  v_req    record;
  v_org_id uuid;
  v_domain text;
begin
  if app.jwt_role() <> 'admin' or not app.is_active_user() then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  select * into v_req from app.hr_requests where id = p_request_id for update;
  if not found then
    raise exception 'hr_request not found' using errcode = 'P0002';
  end if;
  if v_req.status <> 'pending' then
    raise exception 'HR_REQUEST_ALREADY_REVIEWED' using errcode = 'P0001';
  end if;

  if p_approve then
    v_domain := nullif(split_part(v_req.work_email::text, '@', 2), '');
    select id into v_org_id
      from app.organizations
     where lower(name) = lower(v_req.company_name)
     limit 1;
    if v_org_id is null then
      insert into app.organizations (name, website, email_domain, created_by)
      values (v_req.company_name, v_req.website, v_domain, v_req.user_id)
      returning id into v_org_id;
    end if;

    update app.hr_requests
       set status = 'approved', reviewed_by = auth.uid(), reviewed_at = now(), note = p_note
     where id = p_request_id;
    update app.profiles
       set role = 'hr', status = 'active', org_id = v_org_id, updated_at = now()
     where user_id = v_req.user_id;
  else
    update app.hr_requests
       set status = 'rejected', reviewed_by = auth.uid(), reviewed_at = now(), note = p_note
     where id = p_request_id;
    update app.profiles
       set status = 'active', updated_at = now()
     where user_id = v_req.user_id and status = 'pending_hr';
  end if;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (auth.uid(), 'admin', 'hr_reviewed', 'hr_request', p_request_id::text,
          jsonb_build_object('user_id', v_req.user_id, 'approved', p_approve,
                             'org_id', v_org_id, 'note', p_note));

  return v_org_id;
end $$;

revoke execute on function api.request_hr_account(text, text, text, text)  from public, anon;
revoke execute on function api.admin_review_hr_request(bigint, boolean, text) from public, anon;
grant execute on function api.request_hr_account(text, text, text, text)  to authenticated;
grant execute on function api.admin_review_hr_request(bigint, boolean, text) to authenticated;

-- 4. Chỉ ghi hr_requests qua RPC ---------------------------------------------------------
-- Policy hr_request_select (user đọc yêu cầu của mình, admin đọc tất cả) giữ nguyên.
drop policy if exists hr_request_insert      on app.hr_requests;
drop policy if exists hr_request_admin_write on app.hr_requests;
revoke insert, update, delete on app.hr_requests from authenticated, anon;

-- 5. Không tự nâng quyền -----------------------------------------------------------------
-- Hàm security invoker: trong RPC security definer, current_user là owner nên vẫn đổi được;
-- service_role (backend, seed) cũng được. Chỉ chặn lệnh update do chính user gửi lên.
create or replace function app.profiles_guard_privileged()
returns trigger
language plpgsql set search_path = '' as $$
begin
  if current_user in ('authenticated', 'anon')
     and (new.role   is distinct from old.role
       or new.status is distinct from old.status
       or new.org_id is distinct from old.org_id) then
    raise exception 'Không được tự đổi role / status / org_id' using errcode = '42501';
  end if;
  return new;
end $$;

drop trigger if exists profiles_guard_privileged on app.profiles;
create trigger profiles_guard_privileged
  before update on app.profiles
  for each row execute function app.profiles_guard_privileged();

-- 6. Danh sách yêu cầu cho admin ---------------------------------------------------------
create or replace view api.v_admin_hr_requests
with (security_invoker = true) as
select
  r.id,
  r.user_id,
  p.email,
  p.full_name,
  r.company_name,
  r.website,
  r.work_email,
  r.position,
  r.status,
  r.note,
  r.created_at,
  r.reviewed_at,
  r.reviewed_by
from app.hr_requests r
left join app.profiles p on p.user_id = r.user_id
where app.jwt_role() = 'admin' and app.is_active_user();

comment on view api.v_admin_hr_requests is
  'Yêu cầu làm HR kèm email / họ tên người gửi (S5-T01). Chỉ admin đang hoạt động thấy dòng, '
  'người khác nhận 0 dòng. Web lọc theo status, sắp theo created_at desc.';
grant select on api.v_admin_hr_requests to authenticated;
revoke all on api.v_admin_hr_requests from anon;

-- PostgREST (Supabase) đọc lại schema để thấy view / hàm mới ngay
notify pgrst, 'reload schema';
