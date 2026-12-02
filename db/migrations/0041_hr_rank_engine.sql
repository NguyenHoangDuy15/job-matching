-- =====================================================================================
--  Migration 0041 — HR xếp hạng bằng engine chung với phía ứng viên (S6-D01, US-25)
--    1. api.hr_get_rank_inputs(job_id) : JD thêm work_mode, job_family_id; kỹ năng có thêm
--       khóa `skill_id` (= slug, như RPC phía ứng viên). CV trả hồ sơ đủ để dựng đúng truy vấn
--       BM25 và đoạn như API: sections (parsed_sections), kỹ năng `skill_id`, đoạn kèm
--       `content` + `model` để dùng lại vector đã lưu. Bỏ text_redacted (K giờ là BM25 theo
--       hồ sơ, không quét văn bản CV) → nhẹ hơn khi trả 50 CV.
--    2. api.hr_save_rank_results(..., p_corpus_size) : corpus_size = số tin TRONG KHO dùng tính
--       phân vị K/E (đúng nghĩa cột, như /match/jobs); trước đây ghi nhầm số CV.
--    3. api.v_hr_ranked_candidates : ranked_total lấy từ top_n (số CV đã xếp hạng), thêm cột
--       corpus_size ở cuối.
--  Chạy lại nhiều lần được. Cần 0036.
-- =====================================================================================

-- 1. Đầu vào chấm lô --------------------------------------------------------------------
create or replace function api.hr_get_rank_inputs(p_job_id bigint)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_uid uuid := auth.uid();
  v_org uuid := app.jwt_org();
  v_job jsonb;
  v_cvs jsonb;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  select jsonb_build_object(
           'id', j.id,
           'title', j.title,
           'description', j.description,
           'requirements', j.requirements,
           'preferred', j.preferred,
           'years_exp_min', j.years_exp_min,
           'seniority', j.seniority,
           'work_mode', j.work_mode,
           'job_family_id', j.job_family_id,
           'skills', coalesce((
             select jsonb_agg(jsonb_build_object(
                      'skill_id', s.slug,
                      'slug', s.slug,
                      'name', s.name,
                      'level', js.level
                    ) order by js.level, s.slug)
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

  select coalesce(jsonb_agg(cand order by cand_created desc), '[]'::jsonb)
    into v_cvs
    from (
      select
        c.created_at as cand_created,
        jsonb_build_object(
          'cv_id', c.id,
          'display_name', coalesce(c.candidate_label, c.original_name, 'CV ứng viên'),
          'target_title', c.target_title,
          'years_exp', c.years_exp,
          'sections', coalesce(c.parsed_sections, '{}'::jsonb),
          'skills', coalesce((
            select jsonb_agg(jsonb_build_object(
                     'skill_id', s.slug,
                     'slug', s.slug,
                     'name', s.name,
                     'evidence_level', cs.evidence_level,
                     'evidence', cs.evidence,
                     'years', cs.years
                   ) order by s.slug)
              from app.cv_skills cs
              join ref.skills s on s.id = cs.skill_id
             where cs.cv_id = c.id
          ), '[]'::jsonb),
          'chunks', coalesce((
            select jsonb_agg(jsonb_build_object(
                     'section', ch.section,
                     'chunk_no', ch.chunk_no,
                     'content', ch.content,
                     'model', ch.model,
                     'embedding', ch.embedding::text
                   ) order by ch.section, ch.chunk_no)
              from app.cv_chunks ch
             where ch.cv_id = c.id
          ), '[]'::jsonb)
        ) as cand
      from app.cvs c
      where c.org_id = v_org
        and c.job_id = p_job_id
        and c.parse_status = 'parsed'
      order by c.created_at desc
      limit 50
    ) sub;

  return jsonb_build_object('job', v_job, 'candidates', v_cvs);
end $$;

comment on function api.hr_get_rank_inputs(bigint) is
  'JD + tối đa 50 CV đã parsed thuộc (org_id, job_id): hồ sơ, kỹ năng, đoạn + vector để backend '
  'chấm bằng engine chung với phía ứng viên (S6-T04, S6-D01).';
revoke all on function api.hr_get_rank_inputs(bigint) from public, anon;
grant execute on function api.hr_get_rank_inputs(bigint) to authenticated;

-- 2. Lưu kết quả: thêm p_corpus_size (đổi chữ ký → bỏ bản 5 tham số) ----------------------
drop function if exists api.hr_save_rank_results(bigint, jsonb, text, integer, jsonb);

create or replace function api.hr_save_rank_results(
  p_job_id         bigint,
  p_weights        jsonb,
  p_engine_version text,
  p_latency_ms     integer,
  p_results        jsonb,
  p_corpus_size    integer default null
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid        uuid := auth.uid();
  v_org        uuid := app.jwt_org();
  v_req_id     bigint;
  v_count      integer := 0;
  v_input_len  integer := 0;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if not exists (
    select 1 from core.jobs j
     where j.id = p_job_id and j.origin = 'hr' and j.org_id = v_org
  ) then
    raise exception 'job not found' using errcode = 'P0002';
  end if;

  if p_results is null or jsonb_typeof(p_results) <> 'array' then
    raise exception 'results must be an array' using errcode = '22023';
  end if;

  v_input_len := jsonb_array_length(p_results);
  if v_input_len < 1 or v_input_len > 50 then
    raise exception 'results length must be between 1 and 50' using errcode = '22023';
  end if;
  if p_corpus_size is not null and p_corpus_size < 0 then
    raise exception 'corpus_size must be >= 0' using errcode = '22023';
  end if;

  insert into app.match_requests (
    kind, requester_id, job_id, top_n, filters, weights, engine_version, corpus_size, latency_ms
  )
  values (
    'hr_rank',
    v_uid,
    p_job_id,
    v_input_len::smallint,
    '{}'::jsonb,
    coalesce(p_weights, '{"K":0.25,"M":0.35,"E":0.30,"X":0.10}'::jsonb),
    coalesce(nullif(btrim(p_engine_version), ''), 'hr-rank-v2'),
    p_corpus_size,
    greatest(0, coalesce(p_latency_ms, 0))
  )
  returning id into v_req_id;

  insert into app.match_results (
    request_id, rank, job_id, cv_id, score_h, k, m, e, x, gap, explanation
  )
  select
    v_req_id,
    row_number() over (order by ordinality)::smallint,
    p_job_id,
    c.id,
    least(100, greatest(0, round(((e ->> 'score_h')::numeric), 2))),
    nullif(e ->> 'k', '')::real,
    nullif(e ->> 'm', '')::real,
    nullif(e ->> 'e', '')::real,
    nullif(e ->> 'x', '')::real,
    e -> 'gap',
    left(nullif(e ->> 'explanation', ''), 1000)
  from jsonb_array_elements(p_results) with ordinality as t(e, ordinality)
  join app.cvs c
    on c.id = (e ->> 'cv_id')::uuid
   and c.org_id = v_org
   and c.job_id = p_job_id
   and c.parse_status = 'parsed';

  get diagnostics v_count = row_count;
  if v_count = 0 then
    raise exception 'no valid parsed cvs in results' using errcode = '22023';
  end if;

  update app.match_requests set top_n = v_count::smallint where id = v_req_id;

  return jsonb_build_object('request_id', v_req_id, 'ranked_count', v_count,
                            'corpus_size', p_corpus_size);
end $$;

comment on function api.hr_save_rank_results(bigint, jsonb, text, integer, jsonb, integer) is
  'Lưu 1 lượt hr_rank + kết quả (chỉ CV parsed thuộc công ty/JD); corpus_size = số tin trong kho '
  'dùng tính phân vị K/E (S6-T04, S6-D01).';
revoke all on function api.hr_save_rank_results(bigint, jsonb, text, integer, jsonb, integer)
  from public, anon;
grant execute on function api.hr_save_rank_results(bigint, jsonb, text, integer, jsonb, integer)
  to authenticated;

-- 3. View: ranked_total = số CV đã xếp hạng (top_n), corpus_size thêm ở cuối ---------------
create or replace view api.v_hr_ranked_candidates
with (security_invoker = true) as
with latest_req as (
  select distinct on (r.job_id)
    r.id as request_id,
    r.job_id,
    r.engine_version,
    r.top_n::integer as ranked_total,
    r.created_at as ranked_at,
    r.corpus_size
  from app.match_requests r
  where r.kind = 'hr_rank'
    and r.job_id is not null
  order by r.job_id, r.created_at desc, r.id desc
)
select
  lr.request_id,
  lr.ranked_at,
  lr.engine_version,
  lr.ranked_total,
  res.job_id,
  res.cv_id,
  res.rank,
  coalesce(c.candidate_label, c.original_name, 'CV ứng viên') as display_name,
  c.target_title,
  c.years_exp,
  res.score_h,
  res.k,
  res.m,
  res.e,
  res.x,
  res.gap,
  res.explanation,
  coalesce(cr.status::text, 'new') as review_status,
  cr.note as review_note,
  cr.updated_at as review_updated_at,
  coalesce((
    select array_agg(s.slug order by s.slug)
      from app.cv_skills cs
      join ref.skills s on s.id = cs.skill_id
     where cs.cv_id = c.id
  ), '{}'::text[]) as cv_skill_slugs,
  lr.corpus_size
from latest_req lr
join app.match_results res on res.request_id = lr.request_id
join app.cvs c on c.id = res.cv_id and c.parse_status = 'parsed'
left join app.candidate_reviews cr on cr.job_id = res.job_id and cr.cv_id = res.cv_id
where app.jwt_role() = 'hr'
  and app.is_active_user();

comment on view api.v_hr_ranked_candidates is
  'Ứng viên đã xếp hạng của lần hr_rank gần nhất cho từng JD công ty (S6-T04, S6-D01). '
  'ranked_total = số CV đã xếp hạng, corpus_size = số tin trong kho dùng tính phân vị.';
revoke all on api.v_hr_ranked_candidates from public, anon;
grant select on api.v_hr_ranked_candidates to authenticated;

notify pgrst, 'reload schema';
