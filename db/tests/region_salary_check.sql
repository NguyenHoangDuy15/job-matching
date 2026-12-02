-- =====================================================================================
--  Đối chiếu mart.region_salary với đếm tay (S7-H01, US-28)
--  Dán cả file vào Supabase → SQL Editor rồi Run. Kết quả: một dòng tổng + các dòng lệch (nếu có).
--  "khop_het = true" là mọi (tỉnh × nhóm nghề) trong mart bằng số đếm tay.
--
--  Đếm tay viết theo cách khác hàm làm mới (đếm theo từng tin rồi mới nhân theo tỉnh, nhóm 0 tính bằng
--  group by riêng thay cho union all, lương lấy trung bình của các đầu có ghi) để không lặp lại cùng một
--  lỗi. Bước 1 làm mới số của hôm nay (chỉ ghi vào mart). Muốn chỉ đọc thì xóa dòng đó; khi ấy dữ liệu có
--  thể đã đổi sau lần cron chạy gần nhất nên vài dòng có thể lệch nhẹ.
-- =====================================================================================

select mart.refresh_region_salary(current_date);

with
  tin as (   -- mỗi tin crawl đang mở: lương = trung bình các đầu có ghi (min, max hoặc cả hai)
    select j.id, coalesce(j.job_family_id, 0) as fam,
           (select avg(v) from unnest(array[j.salary_min_vnd, j.salary_max_vnd]) v) as luong
      from core.jobs j
     where j.origin = 'crawled' and j.status = 'open'
       and (j.valid_through is null or j.valid_through >= current_date)
  ),
  theo_tinh as (
    select l.province_code, t.fam, t.id, t.luong
      from tin t join core.job_locations l on l.job_id = t.id
  ),
  dem as (     -- nhóm nghề cụ thể: chỉ tin có nhóm; nhóm 0: mọi tin (group by riêng, không union all từng dòng)
    select province_code, fam as job_family_id, count(*) as n_open, count(luong) as n_luong,
           percentile_cont(0.5) within group (order by luong) as p50
      from theo_tinh where fam <> 0 group by province_code, fam
    union all
    select province_code, 0, count(*), count(luong), percentile_cont(0.5) within group (order by luong)
      from theo_tinh group by province_code
  ),
  mart as (
    select * from mart.region_salary where snapshot_date = current_date
  ),
  so as (
    select coalesce(d.province_code, m.province_code) as tinh,
           coalesce(d.job_family_id, m.job_family_id) as nhom,
           d.n_open as tay_n, m.n_open as mart_n,
           d.n_luong as tay_luong, m.n_with_salary as mart_luong,
           case when d.n_luong >= 20 then round(d.p50)::bigint end as tay_p50, m.p50_vnd as mart_p50
      from dem d full join mart m
        on m.province_code = d.province_code and m.job_family_id = d.job_family_id
  ),
  kq as (       -- lương mart lấy (min + max) / 2 chia nguyên: cho lệch P50 tối đa 1 đồng
    select *, (tay_n is distinct from mart_n
               or tay_luong is distinct from mart_luong
               or (tay_p50 is null) <> (mart_p50 is null)
               or abs(coalesce(tay_p50, 0) - coalesce(mart_p50, 0)) > 1) as lech
      from so
  )
select 'TỔNG' as muc, null::int as tinh, null::int as nhom,
       count(*) as so_dong, count(*) filter (where lech) as so_dong_lech, bool_and(not lech) as khop_het,
       null::bigint as tay_n, null::bigint as mart_n, null::bigint as tay_p50, null::bigint as mart_p50
  from kq
union all
select 'LỆCH', tinh, nhom, null, null, null, tay_n, mart_n, tay_p50, mart_p50
  from kq where lech
order by muc desc, tinh, nhom;
