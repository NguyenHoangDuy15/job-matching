-- =====================================================================================
--  Migration 0029 — Khoảng tin cậy Wilson 95% và nhãn xu hướng (S6-H02, US-27)
--  1. mart.refresh_skill_weekly: hằng số tâm khoảng Wilson dùng z²/2 = 1,9208 (z = 1,96) cho khớp hai
--     hằng số còn lại trong cùng công thức (z²/4 = 0,9604, z² = 3,8416). Bản 0001/0028 viết 1,92 nên
--     cận dưới / cận trên có thể lệch ở chữ số thứ 4 và lệch nhãn ở ca sát ngưỡng. Còn lại giữ nguyên 0028.
--       Wilson 95%: (p + z²/2n ± z·√(p(1−p)/n + z²/4n²)) / (1 + z²/n), p = V/N.
--  2. Nhãn (trend_label), quy tắc không đổi:
--       insufficient  V tuần này < 10, hoặc V tuần trước < 10 / chưa có số liệu → "Chưa đủ bằng chứng"
--       up            cận dưới tuần này > cận trên tuần trước (hai khoảng không chồng nhau) → "Đang tăng"
--       down          cận trên tuần này < cận dưới tuần trước                              → "Đang giảm"
--       stable        hai khoảng chồng nhau: chưa đủ bằng chứng nói có thay đổi
--  3. api.v_skill_weekly ẩn dòng V < 10 (AC: "ẩn V < 10"). Bảng mart vẫn giữ để tính tuần sau.
--  4. Tính lại 8 tuần với hằng số mới.
--  Kiểm tay 5 kỹ năng: db/tests/rls_test.sql (khối S6-H02). Chạy lại nhiều lần được. Cần 0028.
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
      round(greatest(0, (v.volume::numeric/n.n_open + 1.9208/n.n_open
            - 1.96*sqrt((v.volume::numeric/n.n_open)*(1 - v.volume::numeric/n.n_open)/n.n_open + 0.9604/(n.n_open::numeric^2)))
            / (1 + 3.8416/n.n_open)), 4) as ci_low,
      round(least(1, (v.volume::numeric/n.n_open + 1.9208/n.n_open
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
left join ref.job_families f on f.id = w.job_family_id
where w.volume >= 10; -- S6-H02: ẩn kỹ năng V < 10 (quá ít tin, Share dao động mạnh)

comment on view api.v_skill_weekly is
  'Kỹ năng theo tuần và nhóm nghề (0 = mọi nhóm), chỉ dòng V >= 10: N tin mở, Volume, Share, ΔShare, '
  'Wilson 95%, nhãn xu hướng (up / down / stable / insufficient). skill_id là slug. Trang Kỹ năng hot (S6-H05).';
grant select on api.v_skill_weekly to anon, authenticated;

-- Tính lại 8 tuần với hằng số Wilson mới (DB trống như CI: không có dòng nào, vẫn chạy được).
select mart.backfill_skill_weekly(8);

notify pgrst, 'reload schema';
