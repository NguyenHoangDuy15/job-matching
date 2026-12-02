-- =====================================================================================
--  Migration 0038 — Đánh giá ứng viên (Mới / Shortlist / Loại) và ghi chú (S6-T06, US-26)
--    1. api.hr_review_candidate(job_id, cv_id, status, note):
--       Upsert app.candidate_reviews cho đúng cặp (job_id, cv_id) thuộc công ty HR,
--       ghi updated_by = auth.uid(), updated_at = now(); trim note, giới hạn ≤ 1000 ký tự.
--       Không tự loại ứng viên, không tự gửi email.
--  Lỗi:
--    42501  không phải HR đang hoạt động hoặc chưa gắn công ty
--    22023  status ngoài new/shortlist/rejected hoặc note quá 1000 ký tự
--    P0002  JD hoặc CV không tồn tại, không khớp cặp (job_id, cv_id) hoặc thuộc công ty khác
--  Chạy lại nhiều lần được. Cần 0001, 0033.
-- =====================================================================================

create or replace function api.hr_review_candidate(
  p_job_id bigint,
  p_cv_id  uuid,
  p_status text,
  p_note   text default null
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid        uuid := auth.uid();
  v_org        uuid := app.jwt_org();
  v_note       text;
  v_updated_at timestamptz;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_job_id is null or p_cv_id is null then
    raise exception 'job_id and cv_id are required' using errcode = '22023';
  end if;

  if p_status is null or p_status not in ('new', 'shortlist', 'rejected') then
    raise exception 'invalid status' using errcode = '22023';
  end if;

  v_note := nullif(btrim(coalesce(p_note, '')), '');
  if v_note is not null and char_length(v_note) > 1000 then
    raise exception 'note too long' using errcode = '22023';
  end if;

  if not exists (
    select 1 from core.jobs j
     where j.id = p_job_id and j.origin = 'hr' and j.org_id = v_org
  ) then
    raise exception 'job not found' using errcode = 'P0002';
  end if;

  if not exists (
    select 1 from app.cvs c
     where c.id = p_cv_id and c.org_id = v_org and c.job_id = p_job_id
  ) then
    raise exception 'candidate cv not found for job' using errcode = 'P0002';
  end if;

  insert into app.candidate_reviews (job_id, cv_id, status, note, updated_by, updated_at)
  values (p_job_id, p_cv_id, p_status::app.candidate_status, v_note, v_uid, now())
  on conflict (job_id, cv_id) do update
     set status     = excluded.status,
         note       = excluded.note,
         updated_by = excluded.updated_by,
         updated_at = now()
  returning updated_at into v_updated_at;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (v_uid, 'hr', 'hr_candidate_reviewed', 'candidate_review',
          p_job_id::text || ':' || p_cv_id::text,
          jsonb_build_object('status', p_status));

  return jsonb_build_object(
    'job_id', p_job_id,
    'cv_id', p_cv_id,
    'status', p_status,
    'note', v_note,
    'updated_at', v_updated_at
  );
end $$;

comment on function api.hr_review_candidate(bigint, uuid, text, text) is
  'HR đặt trạng thái Mới/Shortlist/Loại và ghi chú (≤ 1000 ký tự) cho đúng cặp (job_id, cv_id) của công ty mình (S6-T06).';
revoke all on function api.hr_review_candidate(bigint, uuid, text, text) from public, anon;
grant execute on function api.hr_review_candidate(bigint, uuid, text, text) to authenticated;

notify pgrst, 'reload schema';
