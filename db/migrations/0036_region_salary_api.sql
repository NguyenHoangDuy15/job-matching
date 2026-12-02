-- =====================================================================================
--  Migration 0036 — Địa phương & lương (S7-H01, US-28)
--  mart.region_salary + mart.refresh_region_salary + lịch pg_cron (3:20 hằng ngày) đã có từ 0001 và
--  tính đúng định nghĩa:
--    theo tỉnh (34 đơn vị mới) × nhóm nghề (0 = mọi nhóm): n_open = số tin crawl đang mở có địa điểm ở
--    tỉnh đó (tin ở 2 tỉnh tính cho cả hai); lương mỗi tin = giữa khoảng (min + max) / 2, chỉ ghi một đầu
--    thì lấy đầu đó; P25 / P50 / P75 = percentile_cont trên các tin có lương; ẩn P25–P75 khi tin có
--    lương < 20 (mẫu nhỏ cho phân vị dao động mạnh). disclosure_rate_pct = % tin ghi lương.
--  Bản này:
--   1. refresh_region_salary: tin còn hạn so với p_date (0001 so với current_date nên tính lại cho một
--      ngày khác bị sai); giữ 30 ngày gần nhất. Còn lại giữ nguyên 0001.
--   2. api.v_region_salary: ngày mới nhất, kèm tên tỉnh, vùng, tên nhóm nghề, cho trang Địa phương &
--      lương (S7-H02). Số liệu tổng hợp, không có dữ liệu cá nhân: công khai như mart_read (0001).
--   3. Tính một lần ngay khi chạy migration (DB trống như CI: không có dòng nào, vẫn chạy được).
--  Đối chiếu với đếm tay: db/tests/region_salary_check.sql (dán vào Supabase SQL Editor).
--  Chạy lại nhiều lần được. Cần 0001.
-- =====================================================================================

create or replace function mart.refresh_region_salary(p_date date default current_date) returns void
language plpgsql security definer set search_path = '' as $$
begin
  delete from mart.region_salary where snapshot_date = p_date;
  delete from mart.region_salary where snapshot_date < p_date - 29;

  with open_loc as (
    select l.province_code, coalesce(j.job_family_id, 0) as fam,
           j.id as job_id,
           case
             when j.salary_min_vnd is not null and j.salary_max_vnd is not null then (j.salary_min_vnd + j.salary_max_vnd) / 2
             else coalesce(j.salary_max_vnd, j.salary_min_vnd)
           end as sal_mid
    from core.jobs j
    join core.job_locations l on l.job_id = j.id
    where j.origin = 'crawled' and j.status = 'open'
      and (j.valid_through is null or j.valid_through >= p_date)
  ), expanded as (
    select province_code, fam, job_id, sal_mid from open_loc
    union all
    select province_code, 0 as fam, job_id, sal_mid from open_loc where fam <> 0
  ), agg as (
    select
      province_code,
      fam as job_family_id,
      count(distinct job_id)::int as n_open,
      count(distinct job_id) filter (where sal_mid is not null)::int as n_with_salary,
      percentile_cont(0.25) within group (order by sal_mid)::bigint as p25,
      percentile_cont(0.50) within group (order by sal_mid)::bigint as p50,
      percentile_cont(0.75) within group (order by sal_mid)::bigint as p75
    from expanded
    group by province_code, fam
  )
  insert into mart.region_salary (
    snapshot_date, province_code, job_family_id, n_open, n_with_salary, disclosure_rate_pct, p25_vnd, p50_vnd, p75_vnd
  )
  select
    p_date,
    province_code,
    job_family_id,
    n_open,
    n_with_salary,
    case when n_open > 0 then round(n_with_salary::numeric * 100.0 / n_open, 2) else 0 end,
    case when n_with_salary >= 20 then p25 else null end,
    case when n_with_salary >= 20 then p50 else null end,
    case when n_with_salary >= 20 then p75 else null end
  from agg;
end $$;

comment on function mart.refresh_region_salary(date) is
  'Tin mở và lương P25/P50/P75 theo tỉnh × nhóm nghề (0 = mọi nhóm), ẩn lương khi < 20 tin ghi lương; '
  'giữ 30 ngày (S7-H01, 0036).';
revoke execute on function mart.refresh_region_salary(date) from public, anon, authenticated;

create or replace view api.v_region_salary
with (security_invoker = true) as
with latest as (
  select max(snapshot_date) as snapshot_date from mart.region_salary
)
select
  r.snapshot_date,
  r.province_code,
  p.name      as province,
  p.region,
  r.job_family_id,
  f.name      as job_family,
  r.n_open,
  r.n_with_salary,
  r.disclosure_rate_pct,
  r.p25_vnd,
  r.p50_vnd,
  r.p75_vnd
from mart.region_salary r
join latest l on l.snapshot_date = r.snapshot_date
join ref.provinces p on p.code = r.province_code
left join ref.job_families f on f.id = r.job_family_id;

comment on view api.v_region_salary is
  'Tin mở và lương P25/P50/P75 (VND/tháng) theo tỉnh × nhóm nghề, ngày mới nhất; p25–p75 null khi < 20 tin '
  'ghi lương. Trang Địa phương & lương (S7-H02).';
grant select on api.v_region_salary to anon, authenticated;

select mart.refresh_region_salary(current_date);

notify pgrst, 'reload schema';
