-- =====================================================================================
--  Migration 0026 — Lịch sử Chấm độ khớp (S5-H05, US-20)
--  api.v_my_single_history: 10 lượt chấm CV với MỘT JD gần nhất của người đang đăng nhập
--  (kind = seeker_single, ghi bởi api.save_single_match ở 0022), mỗi dòng một lượt, để trang
--  /cham-do-khop hiện "10 lần chấm gần nhất" và mở lại /cham-do-khop/{id} (api.get_single_match).
--  Cùng khuôn api.v_my_match_history (0021, chỉ lấy seeker_topn).
--  Security invoker: RLS match_req_read, match_res_read, jobs_read / jobs_paste_write của bảng gốc
--  vẫn áp dụng: chỉ thấy lượt của mình, JD dán (origin = user_paste) chỉ chủ thấy, tài khoản bị
--  khóa nhận 0 dòng, anon bị chặn hẳn. Không trả jd_text (đọc ở get_single_match khi mở lại).
--  Chạy lại nhiều lần được. Cần 0001, 0022.
-- =====================================================================================

create or replace view api.v_my_single_history
with (security_invoker = true) as
select
  r.id,
  r.cv_id,
  r.created_at,
  res.score_h,
  res.k, res.m, res.e, res.x,
  j.public_id  as job_public_id,
  j.origin     as job_origin,
  j.title      as job_title,
  c.name       as company_name,
  -- Tin crawl còn nhận hồ sơ không (để hiện nhãn "Đã đóng"); JD dán luôn null.
  case when j.origin = 'crawled'
       then (j.status = 'open' and (j.valid_through is null or j.valid_through >= current_date))
  end          as job_is_open
from (
  select mr.*
    from app.match_requests mr
   where mr.requester_id = auth.uid() and mr.kind = 'seeker_single'
   order by mr.created_at desc, mr.id desc
   limit 10
) r
join app.match_results res on res.request_id = r.id and res.rank = 1
left join core.jobs j on j.id = r.job_id
left join core.companies c on c.id = j.company_id;

comment on view api.v_my_single_history is
  '10 lượt Chấm độ khớp (seeker_single) gần nhất của người đang đăng nhập (S5-H05), mới nhất trước. '
  'Mở lại một lượt: api.get_single_match(id).';
grant select on api.v_my_single_history to authenticated;
revoke all on api.v_my_single_history from anon;

-- PostgREST (Supabase) đọc lại schema để thấy view mới ngay
notify pgrst, 'reload schema';
