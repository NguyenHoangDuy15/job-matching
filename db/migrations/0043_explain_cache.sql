-- =====================================================================================
--  Migration 0043 — API giải thích AI (S7-D02, US-30)
--  POST /explain {request_id, rank} viết 2–3 câu "vì sao hợp + nên bổ sung gì" cho MỘT dòng kết
--  quả đã lưu (Top N, chấm 1 JD, HR xếp hạng). Người dùng KHÔNG gửi bảng kỹ năng: API đọc kết quả
--  đã lưu bằng JWT của chính họ, nên không xin được giải thích cho CV người khác, không đầu độc
--  được cache.
--    1. app.explanations: cache theo (cv_hash, jd_hash, model, audience, table_hash).
--       cv_hash = app.cvs.file_sha256 (quy ước 0008: xóa CV → trigger xóa cache của CV đó).
--       table_hash = sha256(prompt_version + bảng bằng chứng): sửa kỹ năng trong hồ sơ (file CV
--       không đổi) thì bảng đổi → không trả câu cũ. audience: seeker ("bạn") | hr ("ứng viên").
--    2. matcher_ro (role của API) đọc + ghi ĐÚNG app.explanations và ops.llm_* purpose explain;
--       vẫn không đọc app.cvs / app.cv_skills (test RLS nhóm 17).
--    3. api.get_explain_input(request_id, rank): đầu vào cho API, kiểm quyền như match_req_read.
--    4. app.feedback + api.report_explanation: nút "Giải thích này sai", lưu câu bị báo sai; bấm
--       lại chỉ cập nhật một dòng.
--  Chạy lại nhiều lần được. Cần 0001, 0008, 0012 (matcher_ro), 0026.
-- =====================================================================================

-- 1. Cache giải thích ------------------------------------------------------------------------
alter table app.explanations add column if not exists audience text not null default 'seeker';
alter table app.explanations add column if not exists table_hash bytea not null default '\x'::bytea;
alter table app.explanations add column if not exists prompt_version text not null default '';
alter table app.explanations add column if not exists payload jsonb;
do $$ begin
  alter table app.explanations add constraint explanations_audience_chk
    check (audience in ('seeker', 'hr'));
exception when duplicate_object then null; end $$;
do $$ begin
  alter table app.explanations add constraint explanations_body_len_chk
    check (length(body) <= 2000);
exception when duplicate_object then null; end $$;
-- Khóa cũ (cv_hash, jd_hash, model) không phân biệt bảng / người đọc → đổi. Bảng rỗng trên
-- production lúc viết migration (02/12/2026).
alter table app.explanations drop constraint if exists explanations_pkey;
alter table app.explanations add constraint explanations_pkey
  primary key (cv_hash, jd_hash, model, audience, table_hash);
comment on column app.explanations.table_hash is
  'sha256(prompt_version + bảng bằng chứng), src/explain/evidence.py digest (S7-D02).';
comment on column app.explanations.payload is
  '{fit, improve, mentions} đã qua Guard (src/explain/guard.py). Chỉ câu LLM đạt mới vào cache.';

-- 2. Quyền của role API ------------------------------------------------------------------------
grant usage on schema app to matcher_ro;
grant select, insert on app.explanations to matcher_ro;
drop policy if exists matcher_explain_read on app.explanations;
create policy matcher_explain_read on app.explanations for select to matcher_ro using (true);
drop policy if exists matcher_explain_write on app.explanations;
create policy matcher_explain_write on app.explanations for insert to matcher_ro
  with check (length(body) <= 2000);

drop policy if exists matcher_llm_read on ops.llm_cache;
create policy matcher_llm_read on ops.llm_cache for select to matcher_ro
  using (purpose in ('jd_extract', 'explain'));
drop policy if exists matcher_llm_write on ops.llm_cache;
create policy matcher_llm_write on ops.llm_cache for insert to matcher_ro
  with check (purpose in ('jd_extract', 'explain'));
drop policy if exists matcher_llm_usage on ops.llm_usage;
create policy matcher_llm_usage on ops.llm_usage for insert to matcher_ro
  with check (purpose in ('jd_extract', 'explain') and cost_usd >= 0 and input_tokens >= 0
              and output_tokens >= 0);

-- 3. Đầu vào cho POST /explain -----------------------------------------------------------------
-- Quyền như RLS match_req_read: chủ lượt chấm, hoặc HR của công ty sở hữu tin (lượt hr_rank).
-- security definer để đọc được tin đã đóng của Top N cũ; không trả câu trích CV nào ngoài gap
-- (API bỏ câu trích CV trước khi gửi LLM).
create or replace function app.can_read_match_request(p_request_id bigint) returns boolean
language sql stable security definer set search_path = '' as $$
  select app.is_active_user() and exists (
    select 1 from app.match_requests q
     where q.id = p_request_id
       and (   q.requester_id = auth.uid()
            or (q.kind = 'hr_rank' and app.jwt_role() = 'hr' and core.can_read_job(q.job_id))))
$$;

create or replace function api.get_explain_input(p_request_id bigint, p_rank smallint)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_q   app.match_requests;
  v_r   app.match_results;
  v_cv  app.cvs;
  v_job core.jobs;
begin
  if auth.uid() is null or not app.can_read_match_request(p_request_id) then
    raise exception 'not found' using errcode = 'P0002';  -- không lộ lượt chấm có tồn tại không
  end if;
  select * into v_q from app.match_requests where id = p_request_id;
  select * into v_r from app.match_results where request_id = p_request_id and rank = p_rank;
  if not found then
    raise exception 'not found' using errcode = 'P0002';
  end if;
  select * into v_cv from app.cvs where id = coalesce(v_r.cv_id, v_q.cv_id);
  select * into v_job from core.jobs where id = coalesce(v_r.job_id, v_q.job_id);
  if v_cv.id is null or v_job.id is null then
    raise exception 'not found' using errcode = 'P0002';  -- CV đã xóa / tin đã xóa
  end if;
  return jsonb_build_object(
    'kind', v_q.kind,
    'audience', case when v_q.kind = 'hr_rank' then 'hr' else 'seeker' end,
    'engine_version', v_q.engine_version,
    'gap', v_r.gap,
    'score', v_r.score_h,
    'cv_years', v_cv.years_exp,
    'cv_hash', encode(v_cv.file_sha256, 'hex'),
    'jd_hash', encode(coalesce(v_job.content_hash, sha256(convert_to(coalesce(v_job.jd_text,
                concat_ws(E'\n', v_job.title, v_job.description, v_job.requirements,
                          v_job.preferred)), 'UTF8'))), 'hex'),
    'job_title', v_job.title,
    'years_exp_min', v_job.years_exp_min,
    'seniority', v_job.seniority
  );
end $$;
revoke all on function api.get_explain_input(bigint, smallint) from public, anon;
grant execute on function api.get_explain_input(bigint, smallint) to authenticated;
revoke all on function app.can_read_match_request(bigint) from public, anon;
grant execute on function app.can_read_match_request(bigint) to authenticated;

-- 4. "Giải thích này sai" -----------------------------------------------------------------------
alter table app.feedback add column if not exists explanation text;
alter table app.feedback add column if not exists meta jsonb;
comment on column app.feedback.explanation is 'Câu giải thích người dùng báo sai (S7-D02), ≤ 1000 ký tự.';
comment on column app.feedback.meta is '{source, model, prompt_version} của câu bị báo sai.';
create unique index if not exists feedback_explain_once_idx
  on app.feedback (user_id, request_id, rank) where kind = 'explanation_wrong';

create or replace function api.report_explanation(
  p_request_id bigint,
  p_rank       smallint,
  p_text       text,
  p_meta       jsonb default null,
  p_comment    text default null
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_new boolean;
begin
  if auth.uid() is null or not app.can_read_match_request(p_request_id) then
    raise exception 'not found' using errcode = 'P0002';
  end if;
  if not exists (select 1 from app.match_results
                  where request_id = p_request_id and rank = p_rank) then
    raise exception 'not found' using errcode = 'P0002';
  end if;
  if p_meta is not null and jsonb_typeof(p_meta) <> 'object' then
    raise exception 'meta must be an object' using errcode = '22023';
  end if;
  insert into app.feedback (user_id, request_id, rank, kind, comment, explanation, meta)
  values (auth.uid(), p_request_id, p_rank, 'explanation_wrong',
          nullif(left(btrim(coalesce(p_comment, '')), 500), ''),
          left(coalesce(p_text, ''), 1000),
          (select jsonb_object_agg(k, v) from jsonb_each(coalesce(p_meta, '{}'::jsonb)) as e(k, v)
            where k in ('source', 'model', 'prompt_version')))
  on conflict (user_id, request_id, rank) where kind = 'explanation_wrong'
  do update set comment = excluded.comment, explanation = excluded.explanation,
                meta = excluded.meta, created_at = now()
  returning (xmax = 0) into v_new;
  return jsonb_build_object('status', case when v_new then 'saved' else 'updated' end);
end $$;
revoke all on function api.report_explanation(bigint, smallint, text, jsonb, text) from public, anon;
grant execute on function api.report_explanation(bigint, smallint, text, jsonb, text)
  to authenticated;
