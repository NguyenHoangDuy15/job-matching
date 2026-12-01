-- =====================================================================================
--  Migration 0028 — Kỹ năng theo tuần cho trang "Kỹ năng hot" (S6-H01, US-27)
--  mart.skill_weekly + mart.refresh_skill_weekly + lịch pg_cron đã có từ 0001. Bản này:
--   1. refresh_skill_weekly:
--      - bỏ tin đã bị gộp (core.jobs.duplicate_of, 0011): tin trùng vẫn có closed_at lúc gộp nên
--        các tuần trước lúc gộp bị đếm đôi cả N lẫn Volume;
--      - ΔShare khi tuần trước có số liệu của nhóm nghề nhưng kỹ năng có Volume 0 (không có dòng):
--        tính Share tuần này − 0 thay vì null. Tuần trước chưa có số liệu của nhóm nghề → null;
--      - nhãn xu hướng (Wilson 95%, S6-H02) giữ nguyên quy tắc, coi Volume tuần trước thiếu = 0.
--   2. mart.backfill_skill_weekly(p_weeks): dựng lại p_weeks tuần gần nhất theo thứ tự cũ → mới
--      (tuần sau cần tuần trước để tính ΔShare). Tin mở trong tuần = thấy lần đầu trước hết tuần
--      và chưa đóng trước đầu tuần (first_seen_at, closed_at). Chạy 8 tuần một lần ở cuối file.
--   3. api.v_skill_weekly: web đọc số liệu (schema mart không mở qua PostgREST). Số liệu tổng hợp,
--      không có dữ liệu cá nhân: công khai cho anon / authenticated như mart_read (0001).
--  Định nghĩa (proposal US-27): N = tin mở trong tuần của nhóm nghề, Volume V = số tin đó yêu cầu
--  kỹ năng, Share = V / N, ΔShare = Share tuần này − Share tuần trước. Nhóm nghề 0 = mọi nhóm.
--  Ví dụ DoD: Python 14/50 = 28,0% → 15/50 = 30,0%, ΔShare = +0,0200 (db/tests/rls_test.sql).
--  Chạy lại nhiều lần được. Cần 0001, 0011.
-- =====================================================================================

create or replace function mart.refresh_skill_weekly(p_week date) returns void
language plpgsql security definer set search_path = '' as $$
declare
  w_end     date := p_week + 6;
  prev_week date := p_week - 7;
begin
  delete from mart.skill_weekly where week_start = p_week;

  with open_jobs as (
    select j.id, coalesce(j.job_family_id, 0) as fam
    from core.jobs j
    where j.origin = 'crawled'
      and j.duplicate_of is null
      and j.first_seen_at::date <= w_end
      and (j.closed_at is null or j.closed_at::date >= p_week)
  ), fams as (
    select id, fam from open_jobs
    union all select id, 0 from open_jobs where fam <> 0
  ), n as (
    select fam, count(*)::int as n_open from fams group by fam
  ), v as (
    select f.fam, s.skill_id, count(distinct f.id)::int as volume
    from fams f join core.job_skills s on s.job_id = f.id
    group by f.fam, s.skill_id
  ), cur as (
    select
      p_week as week_start,
      v.fam as job_family_id,
      v.skill_id,
      n.n_open,
      v.volume,
      round(v.volume::numeric / n.n_open, 4) as share,
      round(greatest(0, (v.volume::numeric/n.n_open + 1.92/n.n_open
            - 1.96*sqrt((v.volume::numeric/n.n_open)*(1 - v.volume::numeric/n.n_open)/n.n_open + 0.9604/(n.n_open::numeric^2)))
            / (1 + 3.8416/n.n_open)), 4) as ci_low,
      round(least(1, (v.volume::numeric/n.n_open + 1.92/n.n_open
            + 1.96*sqrt((v.volume::numeric/n.n_open)*(1 - v.volume::numeric/n.n_open)/n.n_open + 0.9604/(n.n_open::numeric^2)))
            / (1 + 3.8416/n.n_open)), 4) as ci_high
    from v join n using (fam)
  ), prev_fam as (
    -- Nhóm nghề đã có số liệu tuần trước: chỉ khi đó mới so được (Volume thiếu = 0).
    select distinct job_family_id from mart.skill_weekly where week_start = prev_week
  )
  insert into mart.skill_weekly (
    week_start, job_family_id, skill_id, n_open, volume, share, delta_share, ci_low, ci_high, trend_label
  )
  select
    c.week_start,
    c.job_family_id,
    c.skill_id,
    c.n_open,
    c.volume,
    c.share,
    case when pf.job_family_id is not null then c.share - coalesce(p.share, 0) end as delta_share,
    c.ci_low,
    c.ci_high,
    case
      when c.volume < 10 or pf.job_family_id is null or coalesce(p.volume, 0) < 10 then 'insufficient'
      when c.ci_low > p.ci_high then 'up'
      when c.ci_high < p.ci_low then 'down'
      else 'stable'
    end as trend_label
  from cur c
  left join prev_fam pf on pf.job_family_id = c.job_family_id
  left join mart.skill_weekly p
    on p.week_start = prev_week
   and p.job_family_id = c.job_family_id
   and p.skill_id = c.skill_id;
end $$;

comment on function mart.refresh_skill_weekly(date) is
  'Tính lại một tuần (thứ Hai p_week) của mart.skill_weekly: N, Volume, Share, ΔShare, Wilson 95%, nhãn '
  'xu hướng theo nhóm nghề (0 = mọi nhóm). Cần tuần trước đã có để tính ΔShare (S6-H01, 0028).';

create or replace function mart.backfill_skill_weekly(p_weeks integer default 8) returns integer
language plpgsql security definer set search_path = '' as $$
declare
  this_week date := date_trunc('week', (now() at time zone 'Asia/Ho_Chi_Minh'))::date;
  i integer;
begin
  if p_weeks < 1 or p_weeks > 52 then
    raise exception 'p_weeks phải từ 1 đến 52' using errcode = '22023';
  end if;
  for i in reverse p_weeks - 1 .. 0 loop
    perform mart.refresh_skill_weekly(this_week - 7 * i);
  end loop;
  return p_weeks;
end $$;

comment on function mart.backfill_skill_weekly(integer) is
  'Dựng lại p_weeks tuần gần nhất của mart.skill_weekly (cũ → mới) để có ΔShare và biểu đồ xu hướng (S6-H01).';

revoke execute on function mart.refresh_skill_weekly(date) from public, anon, authenticated;
revoke execute on function mart.backfill_skill_weekly(integer) from public, anon, authenticated;

-- Web đọc qua api (S6-H05 trang Kỹ năng hot). security_invoker: policy mart_read / ref_read áp dụng.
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
  w.trend_label
from mart.skill_weekly w
join ref.skills s on s.id = w.skill_id
left join ref.job_families f on f.id = w.job_family_id;

comment on view api.v_skill_weekly is
  'Kỹ năng theo tuần và nhóm nghề (0 = mọi nhóm): N tin mở, Volume, Share, ΔShare, Wilson 95%, nhãn '
  'xu hướng. skill_id là slug như các API khác. Trang Kỹ năng hot (S6-H05).';
grant select on api.v_skill_weekly to anon, authenticated;

-- Dựng lịch sử 8 tuần ngay khi chạy migration (DB trống như CI: không có dòng nào, vẫn chạy được).
select mart.backfill_skill_weekly(8);

-- PostgREST (Supabase) đọc lại schema để thấy view mới ngay
notify pgrst, 'reload schema';
