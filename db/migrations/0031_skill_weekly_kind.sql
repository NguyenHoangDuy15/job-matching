-- =====================================================================================
--  Migration 0031 — Loại kỹ năng cho trang "Kỹ năng hot" (S6-H05, US-27)
--  api.v_skill_weekly (0029) thêm hai cột ở CUỐI (create or replace view chỉ cho thêm cột ở cuối):
--    kind      ref.skills.kind: hard | framework | tool | cloud | language | domain | soft
--              ('soft' gồm kỹ năng mềm và ngoại ngữ: Giao tiếp, Tiếng Anh, Làm việc nhóm…)
--    category  tên nhóm kỹ năng (ref.skill_categories)
--  Trang mặc định chỉ hiện kỹ năng chuyên môn (bỏ kind = 'soft'): nếu không, top luôn là Giao tiếp,
--  Tiếng Anh. Web đọc qua view này vì api.v_skills chỉ mở cho người đã đăng nhập, còn trang công khai.
--  Giữ nguyên mọi cột cũ và điều kiện ẩn V < 10 của 0029. Chạy lại nhiều lần được. Cần 0029.
-- =====================================================================================

create or replace view api.v_skill_weekly
with (security_invoker = true) as
select
  w.week_start,
  w.job_family_id,
  f.name      as job_family,
  s.slug      as skill_id,
  s.name      as skill,
  w.n_open,
  w.volume,
  w.share,
  w.delta_share,
  w.ci_low,
  w.ci_high,
  w.trend_label,
  s.kind,
  c.name      as category
from mart.skill_weekly w
join ref.skills s on s.id = w.skill_id
left join ref.skill_categories c on c.id = s.category_id
left join ref.job_families f on f.id = w.job_family_id
where w.volume >= 10; -- S6-H02: ẩn kỹ năng V < 10 (quá ít tin, Share dao động mạnh)

comment on view api.v_skill_weekly is
  'Kỹ năng theo tuần và nhóm nghề (0 = mọi nhóm), chỉ dòng V >= 10: N tin mở, Volume, Share, ΔShare, '
  'Wilson 95%, nhãn xu hướng, loại kỹ năng (kind, soft = kỹ năng mềm / ngoại ngữ), nhóm kỹ năng. '
  'skill_id là slug. Trang Kỹ năng hot (S6-H05).';
grant select on api.v_skill_weekly to anon, authenticated;

notify pgrst, 'reload schema';
