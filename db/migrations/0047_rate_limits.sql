-- =====================================================================================
--  Migration 0047 — Rate limit dùng chung nhiều instance (S7-T04, US-33)
--    1. Bảng ops.rate_limits: bộ đếm theo (bucket, sha256(subject), cửa sổ cố định).
--       RLS bật và KHÔNG có policy, thu hồi mọi quyền: chỉ hàm security definer bên dưới chạm tới.
--    2. api.rate_limit_hit(bucket, subject, limit, window_s): tăng bộ đếm nguyên tử và trả
--       {allowed, remaining, limit, retry_after_s}.
--       - Bucket allowlist, tách 2 nhóm:
--           auth_*  (anon được gọi): auth_signup, auth_signin, auth_reset, hr_signup.
--                   subject do web server truyền (IP chuẩn hóa), chỉ lưu bản băm sha256.
--           user    (cần đăng nhập, tài khoản hoạt động): cv_parse, cv_batch, match, jd_parse,
--                   hr_rank, explain, admin_trigger. subject LUÔN lấy từ auth.uid(); mọi giá trị
--                   client gửi bị bỏ qua nên không giả mạo / gây khóa nhầm người khác được.
--       - limit 1..1000, window 1..3600 giây; trả 22023 nếu ngoài khoảng, bucket lạ → 22023,
--         bucket user mà chưa đăng nhập / bị khóa → 42501.
--    3. Dọn dòng cũ ngẫu nhiên (≈1% lượt gọi, tối đa 500 dòng cũ hơn 1 ngày) và ops.purge_rate_limits().
--  Chạy lại nhiều lần được. Cần 0001.
-- =====================================================================================

create table if not exists ops.rate_limits (
  bucket       text        not null,
  subject_hash bytea       not null,
  window_start timestamptz not null,
  hits         integer     not null default 0,
  primary key (bucket, subject_hash, window_start)
);
create index if not exists rate_limits_window_idx on ops.rate_limits (window_start);

alter table ops.rate_limits enable row level security;
revoke all on ops.rate_limits from public, anon, authenticated;

comment on table ops.rate_limits is
  'Bộ đếm rate limit dùng chung nhiều instance (S7-T04). Chỉ api.rate_limit_hit ghi; lưu băm subject, không lưu IP/email.';

create or replace function api.rate_limit_hit(
  p_bucket   text,
  p_subject  text default null,
  p_limit    integer default 10,
  p_window_s integer default 60
)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  c_auth_buckets constant text[] := array['auth_signup', 'auth_signin', 'auth_reset', 'hr_signup'];
  c_user_buckets constant text[] := array[
    'cv_parse', 'cv_batch', 'match', 'jd_parse', 'hr_rank', 'explain', 'admin_trigger'
  ];
  v_uid       uuid := auth.uid();
  v_subject   text;
  v_win_start timestamptz;
  v_hits      integer;
  v_retry     integer;
begin
  if p_bucket is null or not (p_bucket = any (c_auth_buckets) or p_bucket = any (c_user_buckets)) then
    raise exception 'unknown bucket' using errcode = '22023';
  end if;
  if p_limit is null or p_limit < 1 or p_limit > 1000
     or p_window_s is null or p_window_s < 1 or p_window_s > 3600 then
    raise exception 'invalid limit or window' using errcode = '22023';
  end if;

  if p_bucket = any (c_user_buckets) then
    -- Bucket theo người dùng: chỉ tài khoản đang hoạt động, subject = chính auth.uid()
    if v_uid is null or not app.is_active_user() then
      raise exception 'forbidden' using errcode = '42501';
    end if;
    v_subject := v_uid::text;
  else
    v_subject := nullif(btrim(coalesce(p_subject, '')), '');
    if v_subject is null or char_length(v_subject) > 200 then
      raise exception 'invalid subject' using errcode = '22023';
    end if;
  end if;

  v_win_start := to_timestamp(floor(extract(epoch from now()) / p_window_s) * p_window_s);

  insert into ops.rate_limits as r (bucket, subject_hash, window_start, hits)
  values (p_bucket, sha256(convert_to(v_subject, 'UTF8')), v_win_start, 1)
  on conflict (bucket, subject_hash, window_start)
  do update set hits = r.hits + 1
  returning r.hits into v_hits;

  if random() < 0.01 then
    delete from ops.rate_limits
     where ctid in (
       select ctid from ops.rate_limits
        where window_start < now() - interval '1 day'
        limit 500
     );
  end if;

  v_retry := greatest(1, ceil(extract(epoch from (v_win_start + make_interval(secs => p_window_s) - now())))::integer);

  return jsonb_build_object(
    'allowed',        v_hits <= p_limit,
    'remaining',      greatest(0, p_limit - v_hits),
    'limit',          p_limit,
    'retry_after_s',  case when v_hits <= p_limit then 0 else v_retry end
  );
end $$;

comment on function api.rate_limit_hit(text, text, integer, integer) is
  'Tăng bộ đếm rate limit dùng chung (cửa sổ cố định) và trả allowed/remaining/retry_after_s (S7-T04).';
revoke all on function api.rate_limit_hit(text, text, integer, integer) from public;
grant execute on function api.rate_limit_hit(text, text, integer, integer) to anon, authenticated;

create or replace function ops.purge_rate_limits(p_older_than interval default interval '1 day')
returns integer
language plpgsql security definer set search_path = '' as $$
declare
  n integer;
begin
  delete from ops.rate_limits where window_start < now() - p_older_than;
  get diagnostics n = row_count;
  return n;
end $$;
revoke all on function ops.purge_rate_limits(interval) from public, anon, authenticated;

notify pgrst, 'reload schema';
