-- =====================================================================================
--  Migration 0042 — Top N + lọc ứng viên không chấm lại; không chấm lại khi đầu vào không đổi
--  (S6-D02, US-25)
--    1. app.match_requests.input_hash + index lần hr_rank mới nhất theo JD
--       (view và RPC tìm "lần gần nhất" bằng index, không quét mọi lượt chấm).
--    2. api.hr_save_rank_results(..., p_input_hash) : lưu dấu vân tay đầu vào của lượt chấm.
--    3. api.hr_get_rank_inputs : thêm `last_rank` (request_id, input_hash, engine_version,
--       ranked_at, ranked_count) để API trả lại lần chấm cũ khi JD, CV và engine không đổi.
--    4. api.hr_ranked_top(job_id, top_n, min_years, skills, status) : lấy Top N + lọc từ lần
--       chấm gần nhất bằng SQL, KHÔNG chấm lại. Lọc kỹ năng đúng quy tắc FE
--       (`candidateHasSkill`): kỹ năng có trong CV, hoặc khớp trong gap strong/weak.
--    5. api.v_hr_ranked_candidates : tìm lần chấm mới nhất bằng NOT EXISTS + index thay cho
--       DISTINCT ON (lọc job_id đẩy được vào trong; đo 200 JD × 5 lượt: p95 137 → xem báo cáo).
--       Số CV mới chưa xếp hạng (`unranked_parsed`) chỉ trả ở hr_ranked_top (tính 1 lần / JD,
--       không lặp theo từng dòng của view).
--  Chạy lại nhiều lần được. Cần 0041.
-- =====================================================================================

-- 1. Dấu vân tay đầu vào + index lần chấm mới nhất ----------------------------------------
alter table app.match_requests add column if not exists input_hash text;
comment on column app.match_requests.input_hash is
  'sha256 đầu vào lượt hr_rank (JD, kỹ năng, hồ sơ CV, engine, ngày kho tin): trùng → không chấm lại (S6-D02).';
create index if not exists match_requests_hr_latest_idx
  on app.match_requests (job_id, created_at desc, id desc) where kind = 'hr_rank';

-- 2. Lưu kết quả kèm input_hash (đổi chữ ký → bỏ bản 6 tham số của 0041) ------------------
drop function if exists api.hr_save_rank_results(bigint, jsonb, text, integer, jsonb, integer);

create or replace function api.hr_save_rank_results(
  p_job_id         bigint,
  p_weights        jsonb,
  p_engine_version text,
  p_latency_ms     integer,
  p_results        jsonb,
  p_corpus_size    integer default null,
  p_input_hash     text default null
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
  if p_input_hash is not null and p_input_hash !~ '^[0-9a-f]{64}$' then
    raise exception 'input_hash must be sha256 hex' using errcode = '22023';
  end if;

  insert into app.match_requests (
    kind, requester_id, job_id, top_n, filters, weights, engine_version, corpus_size,
    latency_ms, input_hash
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
    greatest(0, coalesce(p_latency_ms, 0)),
    p_input_hash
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

comment on function api.hr_save_rank_results(bigint, jsonb, text, integer, jsonb, integer, text) is
  'Lưu 1 lượt hr_rank + kết quả (chỉ CV parsed thuộc công ty/JD); corpus_size = số tin trong kho, '
  'input_hash = dấu vân tay đầu vào (S6-T04, S6-D01, S6-D02).';
revoke all on function api.hr_save_rank_results(bigint, jsonb, text, integer, jsonb, integer, text)
  from public, anon;
grant execute on function api.hr_save_rank_results(bigint, jsonb, text, integer, jsonb, integer, text)
  to authenticated;

-- 3. Đầu vào chấm lô: thêm last_rank ------------------------------------------------------
create or replace function api.hr_get_rank_inputs(p_job_id bigint)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_uid  uuid := auth.uid();
  v_org  uuid := app.jwt_org();
  v_job  jsonb;
  v_cvs  jsonb;
  v_last jsonb;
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

  select jsonb_build_object(
           'request_id', r.id,
           'input_hash', r.input_hash,
           'engine_version', r.engine_version,
           'ranked_at', r.created_at,
           'ranked_count', r.top_n,
           'corpus_size', r.corpus_size,
           'latency_ms', r.latency_ms)
    into v_last
    from app.match_requests r
   where r.kind = 'hr_rank' and r.job_id = p_job_id
   order by r.created_at desc, r.id desc
   limit 1;

  return jsonb_build_object('job', v_job, 'candidates', v_cvs, 'last_rank', v_last);
end $$;

comment on function api.hr_get_rank_inputs(bigint) is
  'JD + tối đa 50 CV đã parsed thuộc (org_id, job_id) + lần chấm gần nhất (last_rank) để backend '
  'chấm bằng engine chung, hoặc trả lại lần cũ khi đầu vào không đổi (S6-T04, S6-D01, S6-D02).';
revoke all on function api.hr_get_rank_inputs(bigint) from public, anon;
grant execute on function api.hr_get_rank_inputs(bigint) to authenticated;

-- 4. Top N + lọc từ lần chấm gần nhất, không chấm lại -------------------------------------
create or replace function api.hr_ranked_top(
  p_job_id    bigint,
  p_top_n     integer default 10,
  p_min_years numeric default null,
  p_skills    text[]  default null,
  p_status    text    default null
)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_uid  uuid := auth.uid();
  v_org  uuid := app.jwt_org();
  v_req  app.match_requests%rowtype;
  v_out  jsonb;
begin
  if v_uid is null or not app.is_active_user()
     or app.jwt_role() <> 'hr' or v_org is null then
    raise exception 'forbidden' using errcode = '42501';
  end if;
  if not exists (
    select 1 from core.jobs j where j.id = p_job_id and j.origin = 'hr' and j.org_id = v_org
  ) then
    raise exception 'job not found' using errcode = 'P0002';
  end if;
  if p_top_n is not null and (p_top_n < 0 or p_top_n > 50) then
    raise exception 'top_n must be between 0 and 50 (0 = tất cả)' using errcode = '22023';
  end if;
  if p_status is not null and p_status not in ('new', 'shortlist', 'rejected') then
    raise exception 'status must be new, shortlist or rejected' using errcode = '22023';
  end if;

  select * into v_req
    from app.match_requests r
   where r.kind = 'hr_rank' and r.job_id = p_job_id
   order by r.created_at desc, r.id desc
   limit 1;

  if v_req.id is null then  -- JD chưa chấm lần nào: FE gọi POST /match/hr-rank
    return jsonb_build_object('request_id', null, 'ranked_total', 0, 'filtered', 0,
                              'items', '[]'::jsonb,
                              'unranked_parsed', (select count(*) from app.cvs c
                                where c.org_id = v_org and c.job_id = p_job_id
                                  and c.parse_status = 'parsed'));
  end if;

  with ranked as (
    select res.rank, res.cv_id, res.score_h, res.k, res.m, res.e, res.x, res.explanation,
           res.gap,
           coalesce(c.candidate_label, c.original_name, 'CV ứng viên') as display_name,
           c.target_title, c.years_exp,
           coalesce(cr.status::text, 'new') as review_status,
           cr.note as review_note,
           coalesce((select array_agg(s.slug order by s.slug)
                       from app.cv_skills cs join ref.skills s on s.id = cs.skill_id
                      where cs.cv_id = c.id), '{}'::text[]) as cv_skill_slugs
      from app.match_results res
      join app.cvs c on c.id = res.cv_id and c.parse_status = 'parsed' and c.org_id = v_org
      left join app.candidate_reviews cr on cr.job_id = res.job_id and cr.cv_id = res.cv_id
     where res.request_id = v_req.id
  ), filtered as (
    select r.*
      from ranked r
     where (p_status is null or r.review_status = p_status)
       and (p_min_years is null or (r.years_exp is not null and r.years_exp >= p_min_years))
       and (p_skills is null or cardinality(p_skills) = 0 or not exists (
             -- quy tắc candidateHasSkill của FE: có trong CV, hoặc khớp trong gap strong/weak
             select 1 from unnest(p_skills) as want(slug)
              where not (want.slug = any(r.cv_skill_slugs))
                and not exists (
                  select 1
                    from jsonb_array_elements(coalesce(r.gap -> 'strong', '[]'::jsonb)
                                              || coalesce(r.gap -> 'weak', '[]'::jsonb)) g
                   where g ->> 'skill_id' = want.slug or g ->> 'cv_skill' = want.slug)))
  )
  select jsonb_build_object(
           'request_id', v_req.id,
           'ranked_at', v_req.created_at,
           'engine_version', v_req.engine_version,
           'ranked_total', (select count(*) from ranked),
           'corpus_size', v_req.corpus_size,
           'filtered', (select count(*) from filtered),
           'unranked_parsed', (select count(*) from app.cvs c
                                where c.org_id = v_org and c.job_id = p_job_id
                                  and c.parse_status = 'parsed'
                                  and not exists (select 1 from app.match_results m
                                                   where m.request_id = v_req.id
                                                     and m.cv_id = c.id)),
           'items', coalesce((
             select jsonb_agg(jsonb_build_object(
                      'rank', f.rank, 'cv_id', f.cv_id, 'display_name', f.display_name,
                      'target_title', f.target_title, 'years_exp', f.years_exp,
                      'score_h', f.score_h, 'k', f.k, 'm', f.m, 'e', f.e, 'x', f.x,
                      'explanation', f.explanation, 'review_status', f.review_status,
                      'review_note', f.review_note, 'cv_skill_slugs', f.cv_skill_slugs)
                    order by f.rank)
               from (select * from filtered order by rank
                      limit nullif(coalesce(p_top_n, 10), 0)) f
           ), '[]'::jsonb))
    into v_out;
  return v_out;
end $$;

comment on function api.hr_ranked_top(bigint, integer, numeric, text[], text) is
  'Top N ứng viên + lọc (năm KN tối thiểu, kỹ năng bắt buộc, trạng thái review) từ lần hr_rank '
  'gần nhất, KHÔNG chấm lại; top_n 0 = tất cả (S6-D02).';
revoke all on function api.hr_ranked_top(bigint, integer, numeric, text[], text) from public, anon;
grant execute on function api.hr_ranked_top(bigint, integer, numeric, text[], text) to authenticated;

-- 5. View: lần chấm mới nhất bằng NOT EXISTS (lọc job_id dùng được index) -------------
create or replace view api.v_hr_ranked_candidates
with (security_invoker = true) as
with latest_req as (
  -- Lần chấm mới nhất của từng JD bằng NOT EXISTS (không DISTINCT ON): bộ lọc job_id của FE
  -- đẩy được vào đây và dùng index match_requests_hr_latest_idx. DISTINCT ON cũ sắp xếp lại MỌI
  -- lượt chấm của mọi JD cho từng dòng kết quả (đo 200 JD × 5 lượt: 124 ms → xem báo cáo S6-D02).
  select
    r.id as request_id,
    r.job_id,
    r.engine_version,
    r.top_n::integer as ranked_total,
    r.created_at as ranked_at,
    r.corpus_size
  from app.match_requests r
  where r.kind = 'hr_rank'
    and r.job_id is not null
    and not exists (
      select 1 from app.match_requests n
       where n.kind = 'hr_rank' and n.job_id = r.job_id
         and (n.created_at, n.id) > (r.created_at, r.id))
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
  'Ứng viên đã xếp hạng của lần hr_rank gần nhất cho từng JD công ty (S6-T04, S6-D01, S6-D02). '
  'ranked_total = số CV đã xếp hạng, corpus_size = số tin trong kho dùng tính phân vị.';
revoke all on api.v_hr_ranked_candidates from public, anon;
grant select on api.v_hr_ranked_candidates to authenticated;

notify pgrst, 'reload schema';
