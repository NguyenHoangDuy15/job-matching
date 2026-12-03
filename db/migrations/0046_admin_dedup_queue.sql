-- =====================================================================================
--  Migration 0046 — Hàng đợi tin nghi trùng: view so sánh 2 tin & cứng hóa RPC duyệt
--  idempotent có row lock (S7-T03, US-32)
--    1. Thêm cột note trên core.dedup_candidates để lưu ghi chú quyết định của admin.
--    2. View api.v_admin_dedup_queue (security_invoker = true): join cặp (job_a, job_b)
--       kèm công ty, địa điểm, nguồn, lương, ngày đăng/hạn, mô tả/yêu cầu và thông tin người duyệt.
--       Chỉ admin đang hoạt động thấy dòng.
--    3. Cứng hóa api.admin_resolve_dedup(job_a, job_b, decision, note default null):
--       - Khóa dòng FOR UPDATE trên dedup_candidates và 2 dòng core.jobs (theo thứ tự id tránh deadlock).
--       - Idempotent: đã xử lý cùng quyết định → trả already_resolved = true, không gộp lại, không lặp audit.
--       - Conflict: đã xử lý quyết định ngược lại → báo lỗi 40001.
--       - Khi gộp luôn gọi core.merge_jobs (migration 0011), không xóa cứng tin.
--       - Ghi đúng 1 dòng app.audit_log cho mỗi quyết định mới.
--  Chạy lại nhiều lần được. Cần 0001, 0011.
-- =====================================================================================

-- 1. Cột ghi chú quyết định trên core.dedup_candidates ---------------------------------
alter table core.dedup_candidates
  add column if not exists note text;

create index if not exists dedup_reviewed_idx
  on core.dedup_candidates (reviewed_at desc)
  where status <> 'pending';

-- 2. View hàng đợi tin nghi trùng kèm dữ liệu so sánh 2 tin ----------------------------
create or replace view api.v_admin_dedup_queue
with (security_invoker = true) as
select
  c.job_a,
  c.job_b,
  c.similarity,
  c.status,
  c.note,
  c.reviewed_by,
  c.reviewed_at,
  pr.full_name       as reviewer_name,
  pr.email::text     as reviewer_email,
  -- Tin A (luôn có id nhỏ hơn → được giữ lại nếu gộp)
  ja.public_id       as a_public_id,
  ja.title           as a_title,
  ca.name            as a_company_name,
  la.provinces       as a_provinces,
  sa.sources         as a_sources,
  ja.apply_url       as a_apply_url,
  ja.salary_raw      as a_salary_raw,
  ja.salary_min_vnd  as a_salary_min_vnd,
  ja.salary_max_vnd  as a_salary_max_vnd,
  ja.salary_is_negotiable as a_salary_is_negotiable,
  ja.posted_at       as a_posted_at,
  ja.valid_through   as a_valid_through,
  ja.status          as a_status,
  ja.duplicate_of    as a_duplicate_of,
  ja.description     as a_description,
  ja.requirements    as a_requirements,
  -- Tin B (sẽ đóng close_reason='duplicate' nếu gộp)
  jb.public_id       as b_public_id,
  jb.title           as b_title,
  cb.name            as b_company_name,
  lb.provinces       as b_provinces,
  sb.sources         as b_sources,
  jb.apply_url       as b_apply_url,
  jb.salary_raw      as b_salary_raw,
  jb.salary_min_vnd  as b_salary_min_vnd,
  jb.salary_max_vnd  as b_salary_max_vnd,
  jb.salary_is_negotiable as b_salary_is_negotiable,
  jb.posted_at       as b_posted_at,
  jb.valid_through   as b_valid_through,
  jb.status          as b_status,
  jb.duplicate_of    as b_duplicate_of,
  jb.description     as b_description,
  jb.requirements    as b_requirements
from core.dedup_candidates c
join core.jobs ja on ja.id = c.job_a
join core.jobs jb on jb.id = c.job_b
left join core.companies ca on ca.id = ja.company_id
left join core.companies cb on cb.id = jb.company_id
left join app.profiles pr on pr.user_id = c.reviewed_by
left join lateral (
  select string_agg(p.name, ', ' order by p.name) as provinces
    from core.job_locations jl
    join ref.provinces p on p.code = jl.province_code
   where jl.job_id = ja.id
) la on true
left join lateral (
  select string_agg(p.name, ', ' order by p.name) as provinces
    from core.job_locations jl
    join ref.provinces p on p.code = jl.province_code
   where jl.job_id = jb.id
) lb on true
left join lateral (
  select string_agg(distinct s.name, ', ' order by s.name) as sources
    from core.job_sources js
    join ops.sources s on s.id = js.source_id
   where js.job_id = ja.id
) sa on true
left join lateral (
  select string_agg(distinct s.name, ', ' order by s.name) as sources
    from core.job_sources js
    join ops.sources s on s.id = js.source_id
   where js.job_id = jb.id
) sb on true
where app.jwt_role() = 'admin' and app.is_active_user();

comment on view api.v_admin_dedup_queue is
  'Hàng đợi cặp tin nghi trùng kèm đầy đủ trường so sánh 2 tin cho /admin/tin-nghi-trung (S7-T03).';
revoke all on api.v_admin_dedup_queue from public, anon;
grant select on api.v_admin_dedup_queue to authenticated;

-- 3. Cứng hóa api.admin_resolve_dedup: row lock, idempotent, conflict check, audit ------
drop function if exists api.admin_resolve_dedup(bigint, bigint, text);

create or replace function api.admin_resolve_dedup(
  p_job_a    bigint,
  p_job_b    bigint,
  p_decision text,
  p_note     text default null
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_a           bigint;
  v_b           bigint;
  v_decision    text;
  v_note        text;
  v_cand        record;
  v_kept        bigint := null;
  v_reviewed_at timestamptz;
begin
  if app.jwt_role() <> 'admin' or not app.is_active_user() then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if p_job_a is null or p_job_b is null or p_job_a = p_job_b then
    raise exception 'invalid job pair' using errcode = '22023';
  end if;

  v_a := least(p_job_a, p_job_b);
  v_b := greatest(p_job_a, p_job_b);

  v_decision := case lower(btrim(coalesce(p_decision, '')))
    when 'merged'   then 'merged'
    when 'merge'    then 'merged'
    when 'distinct' then 'distinct'
    when 'reject'   then 'distinct'
    else null
  end;
  if v_decision is null then
    raise exception 'decision must be merged or distinct' using errcode = '22023';
  end if;

  v_note := nullif(btrim(coalesce(p_note, '')), '');
  if v_note is not null and char_length(v_note) > 500 then
    raise exception 'note too long' using errcode = '22023';
  end if;

  -- Khóa hàng chờ để 2 admin bấm đồng thời không xử lý chồng nhau
  select job_a, job_b, status, note, reviewed_by, reviewed_at
    into v_cand
    from core.dedup_candidates
   where job_a = v_a and job_b = v_b
   for update;

  if not found then
    raise exception 'dedup candidate not found' using errcode = 'P0002';
  end if;

  -- Đã có quyết định trước đó
  if v_cand.status <> 'pending' then
    if v_cand.status = v_decision then
      -- Idempotent: trả lại kết quả cũ, không gộp lại và không ghi trùng audit
      return jsonb_build_object(
        'job_a',            v_a,
        'job_b',            v_b,
        'decision',         v_cand.status,
        'kept_job_id',      case when v_cand.status = 'merged' then v_a else null end,
        'already_resolved', true,
        'reviewed_by',      v_cand.reviewed_by,
        'reviewed_at',      v_cand.reviewed_at,
        'note',             v_cand.note
      );
    end if;
    raise exception 'candidate already resolved with different decision' using errcode = '40001';
  end if;

  -- Khóa 2 dòng job theo thứ tự id tăng dần để tránh deadlock khi gộp đồng thời
  perform 1 from core.jobs where id in (v_a, v_b) order by id for update;

  update core.dedup_candidates
     set status      = v_decision,
         note        = v_note,
         reviewed_by = auth.uid(),
         reviewed_at = now()
   where job_a = v_a and job_b = v_b
  returning reviewed_at into v_reviewed_at;

  if v_decision = 'merged' then
    v_kept := core.merge_jobs(v_a, v_b);
  end if;

  insert into app.audit_log (actor_id, actor_role, action, entity, entity_id, detail)
  values (
    auth.uid(),
    'admin',
    'dedup_resolved',
    'dedup',
    v_a::text || ':' || v_b::text,
    jsonb_build_object(
      'job_a',       v_a,
      'job_b',       v_b,
      'decision',    v_decision,
      'kept_job_id', v_kept,
      'note',        v_note
    )
  );

  return jsonb_build_object(
    'job_a',            v_a,
    'job_b',            v_b,
    'decision',         v_decision,
    'kept_job_id',      v_kept,
    'already_resolved', false,
    'reviewed_by',      auth.uid(),
    'reviewed_at',      v_reviewed_at,
    'note',             v_note
  );
end $$;

comment on function api.admin_resolve_dedup(bigint, bigint, text, text) is
  'Admin duyệt cặp tin nghi trùng (merged/distinct) có khóa dòng FOR UPDATE, idempotent, chặn conflict và ghi audit_log (S7-T03).';
revoke all on function api.admin_resolve_dedup(bigint, bigint, text, text) from public, anon;
grant execute on function api.admin_resolve_dedup(bigint, bigint, text, text) to authenticated;

notify pgrst, 'reload schema';
