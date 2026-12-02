-- =====================================================================================
--  Migration 0037 — Chi tiết ứng viên & đối chiếu CV gốc cho HR (S6-T05, US-25)
--    1. api.hr_get_candidate_detail(job_id, cv_id):
--       Trả thông tin đúng cặp (job_id, cv_id) thuộc công ty HR:
--         - job (tiêu đề, danh sách kỹ năng bắt buộc/ưu tiên)
--         - candidate (tên hiển thị, chức danh, số năm KN, mime, original_name,
--           storage_path dùng ở server route /tep, file_available kiểm từ storage.objects,
--           keep, delete_after, parse_status)
--         - ranking (lần hr_rank gần nhất cho cặp job_id + cv_id: rank, score_h, k/m/e/x, gap)
--         - cv_skills (bảng app.cv_skills kèm câu trích đã che PII)
--         - review (trạng thái Mới/Shortlist/Loại, ghi chú, updated_at)
--  Lỗi: 42501 không phải HR, P0002 không thấy JD/CV hoặc thuộc công ty khác.
--  Chạy lại nhiều lần được. Cần 0001, 0033, 0036.
-- =====================================================================================

create or replace function api.hr_get_candidate_detail(
  p_job_id bigint,
  p_cv_id  uuid
)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_uid     uuid := auth.uid();
  v_org     uuid := app.jwt_org();
  v_job     jsonb;
  v_cand    jsonb;
  v_ranking jsonb;
  v_skills  jsonb;
  v_review  jsonb;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_job_id is null or p_cv_id is null then
    raise exception 'job_id and cv_id are required' using errcode = '22023';
  end if;

  select jsonb_build_object(
           'id', j.id,
           'title', j.title,
           'years_exp_min', j.years_exp_min,
           'seniority', j.seniority,
           'skills', coalesce((
             select jsonb_agg(jsonb_build_object(
                      'slug', s.slug,
                      'name', s.name,
                      'level', js.level
                    ) order by js.level, s.name)
               from core.job_skills js
               join ref.skills s on s.id = js.skill_id
              where js.job_id = j.id and js.level in ('required', 'preferred')
           ), '[]'::jsonb))
    into v_job
    from core.jobs j
   where j.id = p_job_id and j.origin = 'hr' and j.org_id = v_org;

  if v_job is null then
    raise exception 'job not found' using errcode = 'P0002';
  end if;

  select jsonb_build_object(
           'cv_id', c.id,
           'batch_id', c.batch_id,
           'display_name', coalesce(c.candidate_label, c.original_name, 'CV ứng viên'),
           'original_name', c.original_name,
           'mime', c.mime,
           'size_bytes', c.size_bytes,
           'storage_path', c.storage_path,
           'file_available', exists (
             select 1 from storage.objects o
              where o.bucket_id = 'cvs' and o.name = c.storage_path
           ),
           'target_title', c.target_title,
           'years_exp', c.years_exp,
           'parse_status', c.parse_status,
           'keep', c.keep,
           'delete_after', c.delete_after,
           'created_at', c.created_at
         )
    into v_cand
    from app.cvs c
   where c.id = p_cv_id and c.org_id = v_org and c.job_id = p_job_id;

  if v_cand is null then
    raise exception 'candidate cv not found' using errcode = 'P0002';
  end if;

  select jsonb_build_object(
           'request_id', r.id,
           'ranked_at', r.created_at,
           'engine_version', r.engine_version,
           'rank', res.rank,
           'score_h', res.score_h,
           'k', res.k,
           'm', res.m,
           'e', res.e,
           'x', res.x,
           'gap', res.gap,
           'explanation', res.explanation
         )
    into v_ranking
    from app.match_requests r
    join app.match_results res on res.request_id = r.id
   where r.kind = 'hr_rank'
     and r.job_id = p_job_id
     and res.cv_id = p_cv_id
   order by r.created_at desc, r.id desc
   limit 1;

  select coalesce(jsonb_agg(jsonb_build_object(
           'slug', s.slug,
           'name', s.name,
           'evidence_level', cs.evidence_level,
           'evidence', cs.evidence,
           'years', cs.years
         ) order by cs.evidence_level, s.name), '[]'::jsonb)
    into v_skills
    from app.cv_skills cs
    join ref.skills s on s.id = cs.skill_id
   where cs.cv_id = p_cv_id;

  select coalesce(
           (select jsonb_build_object(
                     'status', cr.status::text,
                     'note', cr.note,
                     'updated_at', cr.updated_at
                   )
              from app.candidate_reviews cr
             where cr.job_id = p_job_id and cr.cv_id = p_cv_id),
           jsonb_build_object('status', 'new', 'note', null, 'updated_at', null)
         )
    into v_review;

  return jsonb_build_object(
    'job', v_job,
    'candidate', v_cand,
    'ranking', v_ranking,
    'cv_skills', v_skills,
    'review', v_review
  );
end $$;

comment on function api.hr_get_candidate_detail(bigint, uuid) is
  'HR đọc chi tiết đúng cặp (job_id, cv_id) của công ty mình kèm gap, cv_skills, review và trạng thái file Storage (S6-T05).';
revoke all on function api.hr_get_candidate_detail(bigint, uuid) from public, anon;
grant execute on function api.hr_get_candidate_detail(bigint, uuid) to authenticated;

notify pgrst, 'reload schema';
