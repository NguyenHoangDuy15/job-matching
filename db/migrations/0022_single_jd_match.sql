-- =====================================================================================
--  Migration 0022 — Chấm độ khớp CV với MỘT JD (S5-D01, US-20)
--  API POST /match/single-jd ghi kết quả bằng JWT người dùng:
--    api.save_single_match  — một lượt chấm (kind = seeker_single) + 1 dòng kết quả. JD dán / tải
--                             file lưu thành tin origin = 'user_paste' của chính người đó (RLS
--                             0001: chỉ chủ xem được; mọi view công khai, kho Top N, gắn kỹ năng
--                             và vector đều chỉ lấy origin = 'crawled' nên JD dán không lộ ra).
--                             Cùng người dán lại đúng nội dung → dùng lại tin cũ (sha256).
--    api.get_single_match   — đọc lại một lượt (trang /cham-do-khop/{request_id}, F5, gửi link
--                             cho chính mình); người khác gọi → P0002 như không tồn tại.
--  Mã lỗi: 42501 chưa đăng nhập · P0002 không thấy CV / tin / lượt chấm · 22023 dữ liệu sai.
--  Chạy lại nhiều lần được. Cần 0013 (match_requests / results), 0003 (core.jobs.jd_text).
-- =====================================================================================

create or replace function api.save_single_match(
  p_cv_id          uuid,
  p_job_id         bigint,   -- tin crawl có sẵn; null khi JD dán / tải file
  p_jd             jsonb,    -- {title, text, sha256, description, requirements, preferred,
                             --  benefits, years_exp_min, seniority, work_mode}; null khi p_job_id
  p_weights        jsonb,
  p_engine_version text,
  p_corpus_size    integer,
  p_latency_ms     integer,
  p_result         jsonb     -- {score, k, m, e, x, gap, explanation}
) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_job   bigint := p_job_id;
  v_req   bigint;
  v_hash  bytea;
  v_title text;
  v_text  text;
begin
  if auth.uid() is null or not app.is_active_user() then
    raise exception 'Cần đăng nhập' using errcode = '42501';
  end if;
  perform 1 from app.cvs c where c.id = p_cv_id and c.owner_user_id = auth.uid();
  if not found then
    raise exception 'Không tìm thấy CV' using errcode = 'P0002';
  end if;
  if (p_job_id is null) = (p_jd is null) then
    raise exception 'Cần đúng một trong p_job_id hoặc p_jd' using errcode = '22023';
  end if;
  if coalesce(btrim(p_engine_version), '') = '' then
    raise exception 'Thiếu engine_version' using errcode = '22023';
  end if;
  if p_result is null or jsonb_typeof(p_result) <> 'object' or p_result -> 'score' is null then
    raise exception 'Kết quả không hợp lệ' using errcode = '22023';
  end if;

  if p_job_id is not null then
    perform 1 from core.jobs j where j.id = p_job_id and j.origin = 'crawled';
    if not found then
      raise exception 'Không tìm thấy tin' using errcode = 'P0002';
    end if;
  else
    v_title := left(btrim(coalesce(p_jd ->> 'title', '')), 200);
    v_text  := p_jd ->> 'text';
    if v_title = '' or coalesce(length(v_text), 0) not between 1 and 20000
       or coalesce(p_jd ->> 'sha256', '') !~ '^[0-9a-f]{64}$' then
      raise exception 'JD không hợp lệ' using errcode = '22023';
    end if;
    v_hash := decode(p_jd ->> 'sha256', 'hex');
    select j.id into v_job from core.jobs j
     where j.origin = 'user_paste' and j.owner_user_id = auth.uid() and j.content_hash = v_hash
     limit 1;
    if v_job is null then
      insert into core.jobs (origin, owner_user_id, title, title_norm, seniority, work_mode,
                             years_exp_min, description, requirements, preferred, benefits,
                             jd_text, content_hash)
      values ('user_paste', auth.uid(), v_title, lower(v_title),
              coalesce(nullif(p_jd ->> 'seniority', ''), 'unknown')::core.seniority,
              coalesce(nullif(p_jd ->> 'work_mode', ''), 'unknown')::core.work_mode,
              (p_jd ->> 'years_exp_min')::numeric, p_jd ->> 'description', p_jd ->> 'requirements',
              p_jd ->> 'preferred', p_jd ->> 'benefits', v_text, v_hash)
      returning id into v_job;
    end if;
  end if;

  insert into app.match_requests (kind, requester_id, cv_id, job_id, top_n, weights,
                                  engine_version, corpus_size, latency_ms)
  values ('seeker_single', auth.uid(), p_cv_id, v_job, 1, coalesce(p_weights, '{}'::jsonb),
          p_engine_version, p_corpus_size, p_latency_ms)
  returning id into v_req;

  insert into app.match_results (request_id, rank, job_id, cv_id, score_h, k, m, e, x, gap,
                                 explanation)
  values (v_req, 1, v_job, p_cv_id, (p_result ->> 'score')::numeric, (p_result ->> 'k')::real,
          (p_result ->> 'm')::real, (p_result ->> 'e')::real, (p_result ->> 'x')::real,
          p_result -> 'gap', p_result ->> 'explanation');

  return jsonb_build_object(
    'request_id', v_req,
    'job_public_id', (select j.public_id from core.jobs j where j.id = v_job),
    'origin', (select j.origin from core.jobs j where j.id = v_job));
end $$;

create or replace function api.get_single_match(p_request_id bigint) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
           'request_id', r.id, 'cv_id', r.cv_id, 'created_at', r.created_at,
           'engine_version', r.engine_version, 'corpus_size', r.corpus_size,
           'latency_ms', r.latency_ms, 'weights', r.weights,
           'score', res.score_h, 'components', jsonb_build_object('K', res.k, 'M', res.m,
                                                                  'E', res.e, 'X', res.x),
           'gap', res.gap, 'explanation', res.explanation,
           'job', jsonb_build_object(
             'public_id', j.public_id, 'origin', j.origin, 'title', j.title,
             'company', c.name, 'status', j.status, 'valid_through', j.valid_through,
             'apply_url', case when j.origin = 'crawled' then j.apply_url end,
             'jd_text', case when j.origin = 'user_paste' then j.jd_text end))
    from app.match_requests r
    join app.match_results res on res.request_id = r.id and res.rank = 1
    join core.jobs j on j.id = r.job_id
    left join core.companies c on c.id = j.company_id
   where r.id = p_request_id and r.kind = 'seeker_single'
     and r.requester_id = (select auth.uid()) and (select app.is_active_user())
$$;

revoke execute on function api.save_single_match(uuid, bigint, jsonb, jsonb, text, integer, integer, jsonb)
  from public, anon;
revoke execute on function api.get_single_match(bigint) from public, anon;
grant execute on function api.save_single_match(uuid, bigint, jsonb, jsonb, text, integer, integer, jsonb)
  to authenticated;
grant execute on function api.get_single_match(bigint) to authenticated;

notify pgrst, 'reload schema';
