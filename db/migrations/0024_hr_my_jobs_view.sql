-- =====================================================================================
--  Migration 0024 — Danh sách JD của công ty cho HR (S5-T04, US-23)
--    1. api.v_hr_my_jobs : JD do HR đăng (origin = 'hr'), kèm cột suy ra ui_status
--                          draft / open / closed để web chia tab Nháp / Đang tuyển / Đã đóng.
--       View chạy với security_invoker nên RLS của core.jobs (jobs_read, 0001) tự áp:
--       HR chỉ thấy JD của org mình, kể cả bản nháp; người khác chỉ thấy JD công khai.
--       Thêm điều kiện jwt_role() in ('hr','admin') để seeker / khách nhận 0 dòng.
--
--  Không có RPC, không có mã lỗi riêng. Chạy lại nhiều lần được. Cần 0001.
-- =====================================================================================

create or replace view api.v_hr_my_jobs
with (security_invoker = true) as
select
  j.id,
  j.public_id,
  j.org_id,
  j.owner_user_id,
  j.title,
  j.status,
  j.is_draft,
  case
    when j.is_draft then 'draft'
    when j.status = 'open' then 'open'
    else 'closed'
  end as ui_status,
  j.posted_at,
  j.valid_through,
  j.closed_at,
  j.created_at,
  j.updated_at
from core.jobs j
where j.origin = 'hr'
  and app.jwt_role() in ('hr', 'admin')
  and app.is_active_user();

comment on view api.v_hr_my_jobs is
  'JD do HR đăng (S5-T04). security_invoker: RLS core.jobs giới hạn theo org của HR. '
  'ui_status: draft (is_draft) / open (status open) / closed (closed hoặc expired). '
  'Web lọc theo ui_status, sắp theo updated_at desc.';
revoke all on api.v_hr_my_jobs from public, anon;
grant select on api.v_hr_my_jobs to authenticated;

-- PostgREST (Supabase) đọc lại schema để thấy view mới ngay
notify pgrst, 'reload schema';
