-- =====================================================================================
-- S8-T01: Feature freeze — Kiểm tra lịch crawl 7 ngày, chất lượng dữ liệu và ngưỡng >= 2.000 tin mở
-- Chế độ: CHỈ ĐỌC (read-only), an toàn khi dán trực tiếp vào Supabase SQL Editor hoặc chạy qua psql.
-- Múi giờ chuẩn: Asia/Ho_Chi_Minh.
-- =====================================================================================

-- -------------------------------------------------------------------------------------
-- 1. Ma trận 7 ngày gần nhất theo từng nguồn đang bật × từng ngày (giờ VN)
-- -------------------------------------------------------------------------------------
with days as (
  select generate_series(
           ((now() at time zone 'Asia/Ho_Chi_Minh')::date - interval '6 days')::date,
           (now() at time zone 'Asia/Ho_Chi_Minh')::date,
           interval '1 day'
         )::date as day_vn
),
runs_7d as (
  select r.source_id,
         (r.started_at at time zone 'Asia/Ho_Chi_Minh')::date as day_vn,
         count(*) as total_runs,
         count(*) filter (where r.status = 'success') as ok_runs,
         count(*) filter (where r.status = 'failed') as failed_runs,
         coalesce(sum(r.items_new), 0) as items_new,
         coalesce(sum(r.items_updated), 0) as items_updated,
         coalesce(sum(r.http_errors), 0) as http_errors,
         max(r.error_sample) filter (where r.status = 'failed') as last_error_sample
  from ops.crawl_runs r
  where (r.started_at at time zone 'Asia/Ho_Chi_Minh')::date
        >= ((now() at time zone 'Asia/Ho_Chi_Minh')::date - interval '6 days')::date
  group by r.source_id, (r.started_at at time zone 'Asia/Ho_Chi_Minh')::date
)
select '1_crawl_7d_matrix' as muc,
       s.code as source_code,
       s.is_enabled,
       d.day_vn,
       coalesce(r.total_runs, 0) as total_runs,
       coalesce(r.ok_runs, 0) as ok_runs,
       coalesce(r.failed_runs, 0) as failed_runs,
       coalesce(r.items_new, 0) as items_new,
       coalesce(r.items_updated, 0) as items_updated,
       coalesce(r.http_errors, 0) as http_errors,
       (s.is_enabled and coalesce(r.ok_runs, 0) = 0) as thieu_run_thanh_cong,
       left(coalesce(r.last_error_sample, ''), 120) as last_error_sample
from ops.sources s
cross join days d
left join runs_7d r on r.source_id = s.id and r.day_vn = d.day_vn
where s.is_enabled = true
order by s.code, d.day_vn;

-- -------------------------------------------------------------------------------------
-- 2. Danh sách các ngày bị thiếu run thành công (chỉ xét nguồn đang bật)
-- -------------------------------------------------------------------------------------
with days as (
  select generate_series(
           ((now() at time zone 'Asia/Ho_Chi_Minh')::date - interval '6 days')::date,
           (now() at time zone 'Asia/Ho_Chi_Minh')::date,
           interval '1 day'
         )::date as day_vn
)
select '2_missing_days' as muc,
       s.code as source_code,
       d.day_vn as ngay_thieu_run
from ops.sources s
cross join days d
where s.is_enabled = true
  and not exists (
    select 1
    from ops.crawl_runs r
    where r.source_id = s.id
      and r.status = 'success'
      and (r.started_at at time zone 'Asia/Ho_Chi_Minh')::date = d.day_vn
  )
order by s.code, d.day_vn;

-- -------------------------------------------------------------------------------------
-- 3. Tổng hợp chất lượng crawl 7 ngày từ ops.quality_reports
-- -------------------------------------------------------------------------------------
select '3_quality_7d' as muc,
       s.code as source_code,
       count(q.run_id) as reports_count,
       round(avg(q.completeness)::numeric, 4) as avg_completeness,
       round(avg(q.validity)::numeric, 4) as avg_validity,
       round(avg(q.uniqueness)::numeric, 4) as avg_uniqueness,
       round(avg(q.salary_parsed_pct)::numeric, 4) as avg_salary_parsed_pct,
       round(avg(q.province_parsed_pct)::numeric, 4) as avg_province_parsed_pct,
       coalesce(sum(q.schema_errors), 0) as total_schema_errors,
       round(max(q.freshness_hours)::numeric, 2) as max_freshness_hours
from ops.sources s
left join ops.crawl_runs r
  on r.source_id = s.id
  and (r.started_at at time zone 'Asia/Ho_Chi_Minh')::date
      >= ((now() at time zone 'Asia/Ho_Chi_Minh')::date - interval '6 days')::date
left join ops.quality_reports q on q.run_id = r.id
where s.is_enabled = true
group by s.code
order by s.code;

-- -------------------------------------------------------------------------------------
-- 4. Đếm số tin đang mở theo đúng định nghĩa production (api.search_jobs / mart.system_daily)
--    Định nghĩa: origin = 'crawled', status = 'open', duplicate_of is null,
--                valid_through is null or valid_through >= hôm nay (giờ VN).
--    KHÔNG nới lỏng định nghĩa để đạt ngưỡng 2.000.
-- -------------------------------------------------------------------------------------
with today as (
  select (now() at time zone 'Asia/Ho_Chi_Minh')::date as day_vn
),
open_jobs as (
  select j.id
  from core.jobs j, today t
  where j.origin = 'crawled'
    and j.status = 'open'
    and j.duplicate_of is null
    and (j.valid_through is null or j.valid_through >= t.day_vn)
)
select '4_open_jobs_total' as muc,
       count(*) as open_jobs_count,
       2000 as target_min,
       (count(*) >= 2000) as dat_nguong_2000
from open_jobs;

-- Phân bổ tin mở theo từng nguồn
with today as (
  select (now() at time zone 'Asia/Ho_Chi_Minh')::date as day_vn
)
select '4b_open_jobs_by_source' as muc,
       o.code as source_code,
       count(distinct js.job_id) as open_jobs_count
from ops.sources o
left join core.job_sources js on js.source_id = o.id and js.is_active = true
left join core.jobs j
  on j.id = js.job_id
  and j.origin = 'crawled'
  and j.status = 'open'
  and j.duplicate_of is null
  and (j.valid_through is null or j.valid_through >= (select day_vn from today))
group by o.code
order by open_jobs_count desc, o.code;

-- -------------------------------------------------------------------------------------
-- 5. Kiểm tra dữ liệu lỗi (read-only / dry-run) để lên phương án dọn an toàn
-- -------------------------------------------------------------------------------------
with today as (
  select (now() at time zone 'Asia/Ho_Chi_Minh')::date as day_vn
),
open_crawled as (
  select j.*
  from core.jobs j, today t
  where j.origin = 'crawled'
    and j.status = 'open'
    and j.duplicate_of is null
)
select '5_data_anomalies' as muc, loai_loi, so_dong
from (
  select 'thieu_hoac_title_qua_ngan' as loai_loi,
         count(*) as so_dong
  from open_crawled
  where title is null or length(btrim(title)) < 4

  union all
  select 'thieu_cong_ty',
         count(*)
  from open_crawled
  where company_id is null

  union all
  select 'apply_url_khong_hop_le',
         count(*)
  from open_crawled
  where apply_url is null or apply_url !~* '^https?://'

  union all
  select 'luong_vo_ly_am_hoac_vuot_1_ty',
         count(*)
  from open_crawled
  where (salary_min_vnd is not null and salary_min_vnd < 0)
     or (salary_max_vnd is not null and salary_max_vnd > 1000000000)
     or (salary_min_vnd is not null and salary_max_vnd is not null and salary_min_vnd > salary_max_vnd)

  union all
  select 'valid_through_bat_thuong',
         count(*)
  from open_crawled, today t
  where (valid_through is not null and posted_at is not null and valid_through < posted_at)
     or (valid_through is not null and valid_through > (t.day_vn + interval '2 years')::date)

  union all
  select 'tin_het_han_nhung_van_open',
         count(*)
  from open_crawled, today t
  where valid_through is not null and valid_through < t.day_vn

  union all
  select 'tin_vang_nhieu_lan_chua_dong',
         count(*)
  from open_crawled
  where missed_runs >= 3

  union all
  select 'hang_cho_trung_dang_cho_duyet',
         count(*)
  from core.dedup_candidates
  where status = 'pending'
) t
order by loai_loi;
