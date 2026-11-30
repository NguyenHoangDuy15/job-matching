-- =====================================================================================
--  Migration 0023 — Bảng kỹ năng 3 nhóm cho Chấm độ khớp (S5-D02, US-21)
--  1. matcher_ro đọc mart.skill_weekly: API nạp "% tin trong nhóm nghề yêu cầu kỹ năng" (tuần
--     mới nhất) vào kho trong RAM. Số liệu tổng hợp, công khai với anon/authenticated sẵn (0001),
--     không có dữ liệu cá nhân.
--  2. api.get_cv_for_match trả thêm `evidence` của từng kỹ năng (câu trích CV đã che PII, lưu ở
--     app.cv_skills từ S3-D04) để hiện đoạn trích JD – CV song song. Thêm khóa, khóa cũ giữ nguyên.
--  core.jobs.job_family_id: cột có sẵn từ 0001, nay được điền khi crawl (config/job_families.yaml).
--  Chạy lại nhiều lần được. Cần 0012 (matcher_ro), 0013.
-- =====================================================================================

grant usage on schema mart to matcher_ro;
grant select on mart.skill_weekly to matcher_ro;
drop policy if exists matcher_read on mart.skill_weekly;
create policy matcher_read on mart.skill_weekly for select to matcher_ro using (true);

create or replace function api.get_cv_for_match(p_cv_id uuid)
returns jsonb
language plpgsql stable security invoker set search_path = '' as $$
declare
  v jsonb;
begin
  if auth.uid() is null then
    raise exception 'Cần đăng nhập' using errcode = '42501';
  end if;
  select jsonb_build_object(
           'cv_id', c.id,
           'parse_status', c.parse_status,
           'target_title', c.target_title,
           'years_exp', c.years_exp,
           'profile_confirmed_at', c.profile_confirmed_at,
           'sections', coalesce(c.parsed_sections, '{}'::jsonb),
           'skills', coalesce((
             select jsonb_agg(jsonb_build_object('skill_id', r.slug, 'name', r.name,
                                                 'evidence_level', s.evidence_level,
                                                 'evidence', s.evidence)
                              order by r.slug)
               from app.cv_skills s
               join ref.skills r on r.id = s.skill_id
              where s.cv_id = c.id
                -- Đã xác nhận: chỉ kỹ năng người dùng giữ lại (bỏ gợi ý mới của lần đọc lại).
                and (c.profile_confirmed_at is null or s.confirmed)
           ), '[]'::jsonb))
    into v
    from app.cvs c
   where c.id = p_cv_id and c.owner_user_id = auth.uid();
  if v is null then
    raise exception 'Không tìm thấy CV' using errcode = 'P0002';
  end if;
  return v;
end $$;

notify pgrst, 'reload schema';
