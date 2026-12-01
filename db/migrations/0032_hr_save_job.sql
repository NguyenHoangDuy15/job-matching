-- =====================================================================================
--  Migration 0032 — HR tạo / sửa / lưu JD (S5-T05, US-23)
--  Web gọi /jd/parse để trích kỹ năng, HR chỉnh lại kỹ năng bắt buộc / ưu tiên rồi lưu.
--    1. api.hr_save_job : tạo mới (p_job_id null) hoặc sửa JD của công ty mình, kèm danh
--                         sách kỹ năng [{slug, level}] (level: required / preferred).
--                         p_action: draft   → lưu nháp (is_draft = true)
--                                   publish → đăng tuyển (status open, posted_at hôm nay)
--                                   close   → đóng tin (status closed)
--                         Kỹ năng được thay toàn bộ, extractor = 'human'. Ghi audit_log.
--    2. api.hr_get_job  : đọc một JD của công ty mình kèm kỹ năng, để mở form sửa.
--
--  Mã lỗi (web dịch sang tiếng Việt theo errcode):
--    42501  chưa đăng nhập / tài khoản bị khóa / không phải HR / chưa gắn công ty
--    22023  thiếu tiêu đề, hành động không hợp lệ, cấp độ hoặc enum không hợp lệ
--    P0002  không thấy JD (hoặc JD thuộc công ty khác)
--  Chạy lại nhiều lần được. Cần 0001.
-- =====================================================================================

-- 1. Lưu JD -----------------------------------------------------------------------------
create or replace function api.hr_save_job(
  p_job_id        bigint,
  p_title         text,
  p_description   text,
  p_requirements  text,
  p_preferred     text,
  p_benefits      text,
  p_years_exp_min numeric,
  p_seniority     text,
  p_work_mode     text,
  p_job_family_id smallint,
  p_action        text,
  p_skills        jsonb
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid       uuid := auth.uid();
  v_org       uuid := app.jwt_org();
  v_job_id    bigint;
  v_public_id uuid;
  v_title     text := btrim(coalesce(p_title, ''));
  v_seniority core.seniority;
  v_work_mode core.work_mode;
  v_skills    int := 0;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() not in ('hr', 'admin') or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if v_title = '' or length(v_title) > 300 then
    raise exception 'title is required' using errcode = '22023';
  end if;
  if p_action is null or p_action not in ('draft', 'publish', 'close') then
    raise exception 'invalid action' using errcode = '22023';
  end if;
  if p_years_exp_min is not null and (p_years_exp_min < 0 or p_years_exp_min > 50) then
    raise exception 'invalid years_exp_min' using errcode = '22023';
  end if;
  if p_skills is not null and jsonb_typeof(p_skills) <> 'array' then
    raise exception 'skills must be an array' using errcode = '22023';
  end if;
  if exists (
    select 1 from jsonb_array_elements(coalesce(p_skills, '[]'::jsonb)) e
     where coalesce(e->>'level', '') not in ('required', 'preferred')
  ) then
    raise exception 'invalid skill level' using errcode = '22023';
  end if;

  begin
    v_seniority := coalesce(nullif(btrim(p_seniority), ''), 'unknown')::core.seniority;
    v_work_mode := coalesce(nullif(btrim(p_work_mode), ''), 'unknown')::core.work_mode;
  exception when invalid_text_representation then
    raise exception 'invalid seniority or work_mode' using errcode = '22023';
  end;

  if p_job_id is null then
    insert into core.jobs (origin, org_id, owner_user_id, title, title_norm, job_family_id,
                           seniority, work_mode, years_exp_min, description, requirements,
                           preferred, benefits, status, is_draft, posted_at, closed_at)
    values ('hr', v_org, v_uid, v_title, lower(v_title), p_job_family_id,
            v_seniority, v_work_mode, p_years_exp_min, nullif(btrim(p_description), ''),
            nullif(btrim(p_requirements), ''), nullif(btrim(p_preferred), ''),
            nullif(btrim(p_benefits), ''),
            case when p_action = 'close' then 'closed' else 'open' end::core.job_status,
            p_action = 'draft',
            case when p_action = 'publish' then current_date end,
            case when p_action = 'close' then now() end)
    returning id, public_id into v_job_id, v_public_id;
  else
    select j.id into v_job_id
      from core.jobs j
     where j.id = p_job_id and j.origin = 'hr' and j.org_id = v_org
     for update;
    if v_job_id is null then
      raise exception 'job not found' using errcode = 'P0002';
    end if;

    update core.jobs j
       set title         = v_title,
           title_norm    = lower(v_title),
           job_family_id = p_job_family_id,
           seniority     = v_seniority,
           work_mode     = v_work_mode,
           years_exp_min = p_years_exp_min,
           description   = nullif(btrim(p_description), ''),
           requirements  = nullif(btrim(p_requirements), ''),
           preferred     = nullif(btrim(p_preferred), ''),
           benefits      = nullif(btrim(p_benefits), ''),
           is_draft      = case p_action when 'draft' then true
                                         else false end,
           status        = case p_action when 'publish' then 'open'::core.job_status
                                         when 'close' then 'closed'::core.job_status
                                         else j.status end,
           posted_at     = case when p_action = 'publish' then coalesce(j.posted_at, current_date)
                                else j.posted_at end,
           closed_at     = case p_action when 'publish' then null
                                         when 'close' then coalesce(j.closed_at, now())
                                         else j.closed_at end
     where j.id = v_job_id
    returning j.public_id into v_public_id;
  end if;

  -- Thay toàn bộ kỹ năng: HR là nguồn sự thật cho JD của mình
  delete from core.job_skills where job_id = v_job_id;

  insert into core.job_skills (job_id, skill_id, level, extractor, confidence)
  select distinct on (s.id) v_job_id, s.id, (e->>'level')::core.req_level, 'human', 1
    from jsonb_array_elements(coalesce(p_skills, '[]'::jsonb)) e
    join ref.skills s on s.slug = e->>'slug'
   order by s.id, case e->>'level' when 'required' then 0 else 1 end;
  get diagnostics v_skills = row_count;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (v_uid, app.jwt_role(), 'hr_job_saved', 'job', v_job_id::text,
          jsonb_build_object('action', p_action, 'created', p_job_id is null,
                             'title', v_title, 'skills', v_skills));

  return jsonb_build_object('id', v_job_id, 'public_id', v_public_id, 'skills', v_skills);
end $$;

comment on function api.hr_save_job(bigint, text, text, text, text, text, numeric, text, text, smallint, text, jsonb) is
  'HR tạo / sửa JD của công ty mình (S5-T05). p_action: draft / publish / close. '
  'p_skills: [{slug, level}] với level required / preferred; thay toàn bộ kỹ năng. '
  'Lỗi: 42501 không phải HR, 22023 dữ liệu sai, P0002 không thấy JD.';
revoke all on function api.hr_save_job(bigint, text, text, text, text, text, numeric, text, text, smallint, text, jsonb) from public, anon;
grant execute on function api.hr_save_job(bigint, text, text, text, text, text, numeric, text, text, smallint, text, jsonb) to authenticated;

-- 2. Đọc JD để sửa ----------------------------------------------------------------------
create or replace function api.hr_get_job(p_job_id bigint)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_org uuid := app.jwt_org();
  v_out jsonb;
begin
  if auth.uid() is null or not app.is_active_user()
     or app.jwt_role() not in ('hr', 'admin') or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  select jsonb_build_object(
           'id', j.id,
           'public_id', j.public_id,
           'title', j.title,
           'description', j.description,
           'requirements', j.requirements,
           'preferred', j.preferred,
           'benefits', j.benefits,
           'years_exp_min', j.years_exp_min,
           'seniority', j.seniority,
           'work_mode', j.work_mode,
           'job_family_id', j.job_family_id,
           'status', j.status,
           'is_draft', j.is_draft,
           'ui_status', case when j.is_draft then 'draft'
                             when j.status = 'open' then 'open' else 'closed' end,
           'skills', coalesce((
             select jsonb_agg(jsonb_build_object('slug', s.slug, 'name', s.name,
                                                 'level', js.level)
                              order by js.level, s.name)
               from core.job_skills js
               join ref.skills s on s.id = js.skill_id
              where js.job_id = j.id and js.level in ('required', 'preferred')
           ), '[]'::jsonb))
    into v_out
    from core.jobs j
   where j.id = p_job_id and j.origin = 'hr' and j.org_id = v_org;

  if v_out is null then
    raise exception 'job not found' using errcode = 'P0002';
  end if;
  return v_out;
end $$;

comment on function api.hr_get_job(bigint) is
  'HR đọc một JD của công ty mình kèm kỹ năng [{slug, name, level}] để mở form sửa (S5-T05). '
  'Lỗi: 42501 không phải HR, P0002 không thấy JD hoặc JD thuộc công ty khác.';
revoke all on function api.hr_get_job(bigint) from public, anon;
grant execute on function api.hr_get_job(bigint) to authenticated;

-- PostgREST (Supabase) đọc lại schema để thấy RPC mới ngay
notify pgrst, 'reload schema';
