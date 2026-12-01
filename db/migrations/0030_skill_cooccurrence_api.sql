-- =====================================================================================
--  Migration 0030 — Kỹ năng hay đi cùng (S6-H03, US-27)
--  mart.skill_cooccurrence + mart.refresh_skill_cooccurrence + lịch pg_cron (3:10 hằng ngày) đã có từ
--  0001 và tính đúng định nghĩa:
--    N = số tin crawl đang mở; n_a, n_b = số tin yêu cầu kỹ năng A, B; n_ab = số tin yêu cầu cả hai;
--    lift = n_ab × N / (n_a × n_b), chỉ giữ cặp có n_ab ≥ 10 JD chung (cặp hiếm cho lift ảo).
--    Ví dụ DoD: N = 100, n_a = 16, n_b = 10, n_ab = 10 → lift = 1000 / 160 = 6,25 (db/tests/rls_test.sql).
--  Bản này:
--   1. refresh_skill_cooccurrence giữ 14 ngày gần nhất: cron chạy mỗi ngày với period_start = hôm nay nên
--      bảng phình mãi (số cặp × số ngày). Phần tính giữ nguyên 0001.
--   2. api.v_skill_pairs: web đọc (schema mart không mở qua PostgREST). Mỗi cặp ra HAI dòng (A → B và
--      B → A) của ngày mới nhất, để trang Kỹ năng hot (S6-H06) lọc theo một kỹ năng rồi lấy top 5 theo
--      lift. share_given_skill = n_ab / n_a: "x% tin cần A cũng cần B". Số liệu tổng hợp, công khai như
--      mart_read (0001).
--   3. Tính một lần ngay khi chạy migration (DB trống như CI: không có dòng nào, vẫn chạy được).
--  Chạy lại nhiều lần được. Cần 0001.
-- =====================================================================================

create or replace function mart.refresh_skill_cooccurrence(p_period_start date default current_date) returns void
language plpgsql security definer set search_path = '' as $$
begin
  delete from mart.skill_cooccurrence where period_start = p_period_start;
  -- Giữ 14 ngày gần nhất (đủ để so hôm nay với tuần trước nếu cần), bỏ phần cũ hơn.
  delete from mart.skill_cooccurrence where period_start < p_period_start - 13;

  with open_jobs as (
    select j.id
    from core.jobs j
    where j.origin = 'crawled' and j.status = 'open'
      and (j.valid_through is null or j.valid_through >= current_date)
  ), tot as (
    select count(*)::int as n_total from open_jobs
  ), js as (
    select distinct s.job_id, s.skill_id
    from core.job_skills s
    join open_jobs o on o.id = s.job_id
  ), counts as (
    select skill_id, count(*)::int as n_k from js group by skill_id
  ), pairs as (
    select a.skill_id as skill_a, b.skill_id as skill_b, count(*)::int as n_ab
    from js a
    join js b on a.job_id = b.job_id and a.skill_id < b.skill_id
    group by a.skill_id, b.skill_id
    having count(*) >= 10
  )
  insert into mart.skill_cooccurrence (period_start, skill_a, skill_b, n_ab, n_a, n_b, n_total, lift)
  select
    p_period_start,
    p.skill_a,
    p.skill_b,
    p.n_ab,
    ca.n_k,
    cb.n_k,
    t.n_total,
    round((p.n_ab::numeric * t.n_total) / nullif(ca.n_k::numeric * cb.n_k, 0), 3)
  from pairs p
  join counts ca on ca.skill_id = p.skill_a
  join counts cb on cb.skill_id = p.skill_b
  cross join tot t
  where t.n_total > 0;
end $$;

comment on function mart.refresh_skill_cooccurrence(date) is
  'Lift cho cặp kỹ năng có ≥ 10 tin đang mở chung (lift = n_ab·N / (n_a·n_b)); giữ 14 ngày gần nhất (S6-H03, 0030).';
revoke execute on function mart.refresh_skill_cooccurrence(date) from public, anon, authenticated;

create or replace view api.v_skill_pairs
with (security_invoker = true) as
with latest as (
  select max(period_start) as period_start from mart.skill_cooccurrence
), both_ways as (
  select c.period_start, c.skill_a as skill, c.skill_b as partner, c.n_ab, c.n_a as n_skill, c.n_b as n_partner,
         c.n_total, c.lift
    from mart.skill_cooccurrence c join latest l on l.period_start = c.period_start
  union all
  select c.period_start, c.skill_b, c.skill_a, c.n_ab, c.n_b, c.n_a, c.n_total, c.lift
    from mart.skill_cooccurrence c join latest l on l.period_start = c.period_start
)
select
  b.period_start,
  s.slug      as skill_id,
  s.name      as skill,
  p.slug      as partner_id,
  p.name      as partner,
  b.n_ab,
  b.n_skill,
  b.n_partner,
  b.n_total,
  b.lift,
  round(b.n_ab::numeric / nullif(b.n_skill, 0), 4) as share_given_skill
from both_ways b
join ref.skills s on s.id = b.skill
join ref.skills p on p.id = b.partner;

comment on view api.v_skill_pairs is
  'Kỹ năng hay đi cùng (ngày mới nhất), mỗi cặp hai chiều: skill → partner, n_ab tin chung, lift, '
  'share_given_skill = n_ab / n_skill. Lọc skill_id rồi sắp lift giảm dần lấy top 5 (S6-H06).';
grant select on api.v_skill_pairs to anon, authenticated;

select mart.refresh_skill_cooccurrence(current_date);

notify pgrst, 'reload schema';
