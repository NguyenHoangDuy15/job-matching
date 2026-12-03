-- =====================================================================================
--  Ma trận quyền RLS/RPC (S7-T04, US-33): 6 vai trò × 14 đối tượng chính = 84 ô kiểm tra.
--  Vai trò: anon · seeker · HR công ty A · HR công ty B · admin · HR bị khóa (JWT cũ vẫn ghi active).
--  Mỗi ô đặt role Postgres + request.jwt.claims rồi chạy một câu truy vấn / lời gọi RPC:
--    - bảng / view  → '0' (không thấy dòng), 'pos' (thấy ≥ 1 dòng) hoặc 'denied' (bị chặn quyền)
--    - RPC          → 'ok' hoặc mã SQLSTATE (42501 bị từ chối, P0002 không thuộc công ty ...)
--  Chạy sau migration + seed (db/seed): psql -v ON_ERROR_STOP=1 -f db/tests/rls_matrix_test.sql
--  File tự tạo dữ liệu riêng (UUID tiền tố a7000000-...) và dọn sạch ở cuối; dừng với lỗi nếu có ô FAIL.
-- =====================================================================================

create temp table results(test text, got text, expected text);

-- Thực thi 1 ô: đổi role + claims cục bộ, chạy, rồi trả kết quả đã phân loại
create function pg_temp.as_probe(p_role text, p_claims text, p_sql text, p_kind text)
returns text
language plpgsql as $$
declare
  v_n   bigint;
  v_out text;
begin
  execute format('set local role %I', p_role);
  perform set_config('request.jwt.claims', p_claims, true);
  begin
    if p_kind = 'count' then
      execute 'select count(*) from (' || p_sql || ') q' into v_n;
      v_out := case when v_n = 0 then '0' else 'pos' end;
    else
      execute p_sql;
      v_out := 'ok';
    end if;
  exception when others then
    if p_kind = 'count' then
      v_out := case when sqlstate = '42501' then 'denied' else 'err:' || sqlstate end;
    else
      v_out := sqlstate;
    end if;
  end;
  execute 'reset role';
  return v_out;
end $$;

-- 1. Dữ liệu thử nghiệm ---------------------------------------------------------------------
insert into app.organizations (id, name) values
  ('a7000000-0000-0000-0000-0000000000a1', 'Matrix Org A'),
  ('a7000000-0000-0000-0000-0000000000b1', 'Matrix Org B');

insert into auth.users (id, email, raw_user_meta_data) values
  ('a7000000-0000-0000-0000-000000000001', 'mx.seeker@x.vn',  '{"full_name":"Matrix Seeker"}'::jsonb),
  ('a7000000-0000-0000-0000-000000000002', 'mx.hra@x.vn',     '{"full_name":"Matrix HR A"}'::jsonb),
  ('a7000000-0000-0000-0000-000000000003', 'mx.hrb@x.vn',     '{"full_name":"Matrix HR B"}'::jsonb),
  ('a7000000-0000-0000-0000-000000000004', 'mx.admin@x.vn',   '{"full_name":"Matrix Admin"}'::jsonb),
  ('a7000000-0000-0000-0000-000000000005', 'mx.locked@x.vn',  '{"full_name":"Matrix Locked HR"}'::jsonb);

update app.profiles set role = 'hr', org_id = 'a7000000-0000-0000-0000-0000000000a1'
 where user_id = 'a7000000-0000-0000-0000-000000000002';
update app.profiles set role = 'hr', org_id = 'a7000000-0000-0000-0000-0000000000b1'
 where user_id = 'a7000000-0000-0000-0000-000000000003';
update app.profiles set role = 'admin'
 where user_id = 'a7000000-0000-0000-0000-000000000004';
update app.profiles set role = 'hr', org_id = 'a7000000-0000-0000-0000-0000000000a1',
       status = 'locked', locked_reason = 'matrix test'
 where user_id = 'a7000000-0000-0000-0000-000000000005';

insert into core.jobs (origin, org_id, title, title_norm)
values ('hr', 'a7000000-0000-0000-0000-0000000000a1', 'Matrix HR Job A', 'matrix hr job a')
returning id as mx_job \gset

insert into app.cvs (id, org_id, job_id, uploaded_by, storage_path, file_sha256, mime, size_bytes, parse_status)
values ('a7000000-0000-0000-0000-0000000000c1', 'a7000000-0000-0000-0000-0000000000a1', :mx_job,
        'a7000000-0000-0000-0000-000000000002', 'o/matrix/' || :mx_job || '.pdf',
        decode(repeat('a7', 32), 'hex'), 'application/pdf', 1000, 'parsed');

-- 2. Danh sách vai trò (thứ tự cố định: anon, seeker, hr_a, hr_b, admin, locked_hr) ---------
create temp table pr(i int, key text, pg_role text, claims text);
insert into pr values
  (1, 'anon',      'anon',          '{}'),
  (2, 'seeker',    'authenticated', '{"sub":"a7000000-0000-0000-0000-000000000001","user_role":"seeker","account_status":"active"}'),
  (3, 'hr_a',      'authenticated', '{"sub":"a7000000-0000-0000-0000-000000000002","user_role":"hr","account_status":"active","org_id":"a7000000-0000-0000-0000-0000000000a1"}'),
  (4, 'hr_b',      'authenticated', '{"sub":"a7000000-0000-0000-0000-000000000003","user_role":"hr","account_status":"active","org_id":"a7000000-0000-0000-0000-0000000000b1"}'),
  (5, 'admin',     'authenticated', '{"sub":"a7000000-0000-0000-0000-000000000004","user_role":"admin","account_status":"active"}'),
  (6, 'locked_hr', 'authenticated', '{"sub":"a7000000-0000-0000-0000-000000000005","user_role":"hr","account_status":"active","org_id":"a7000000-0000-0000-0000-0000000000a1"}');

-- 3. Ma trận kỳ vọng: mỗi đối tượng có mảng 6 giá trị theo thứ tự vai trò ---------------------
create temp table mx(ord int, obj text, kind text, q text, exp text[]);

insert into mx values
  (1,  'app.profiles (hồ sơ HR A)', 'count',
       $q$select 1 from app.profiles where user_id = 'a7000000-0000-0000-0000-000000000002'$q$,
       array['denied', '0', 'pos', '0', 'pos', '0']),
  (2,  'app.audit_log', 'count',
       $q$select 1 from app.audit_log$q$,
       array['denied', '0', '0', '0', 'pos', '0']),
  (3,  'ops.sources', 'count',
       $q$select 1 from ops.sources$q$,
       array['denied', '0', '0', '0', 'pos', '0']),
  (4,  'api.v_admin_users', 'count',
       $q$select 1 from api.v_admin_users$q$,
       array['denied', '0', '0', '0', 'pos', '0']),
  (5,  'api.v_admin_sources', 'count',
       $q$select 1 from api.v_admin_sources$q$,
       array['denied', '0', '0', '0', 'pos', '0']),
  (6,  'api.v_admin_organizations', 'count',
       $q$select 1 from api.v_admin_organizations$q$,
       array['denied', '0', '0', '0', 'pos', '0']),
  (7,  'app.organizations (công ty A)', 'count',
       $q$select 1 from app.organizations where id = 'a7000000-0000-0000-0000-0000000000a1'$q$,
       array['denied', '0', 'pos', '0', 'pos', '0']);

insert into mx values
  (8,  'core.jobs (JD của HR A)', 'count',
       format($q$select 1 from core.jobs where id = %s$q$, :mx_job),
       array['0', '0', 'pos', '0', 'pos', '0']),
  (9,  'app.cvs (CV ứng viên của HR A)', 'count',
       $q$select 1 from app.cvs where id = 'a7000000-0000-0000-0000-0000000000c1'$q$,
       array['denied', '0', 'pos', '0', '0', '0']),
  (10, 'rpc admin_set_role', 'rpc',
       $q$select api.admin_set_role('a7000000-0000-0000-0000-000000000001'::uuid, 'seeker')$q$,
       array['42501', '42501', '42501', '42501', 'ok', '42501']),
  (11, 'rpc admin_resolve_dedup', 'rpc',
       $q$select api.admin_resolve_dedup(999990, 999991, 'distinct')$q$,
       array['42501', '42501', '42501', '42501', 'P0002', '42501']),
  (12, 'rpc hr_review_candidate', 'rpc',
       format($q$select api.hr_review_candidate(%s, 'a7000000-0000-0000-0000-0000000000c1'::uuid, 'shortlist')$q$, :mx_job),
       array['42501', '42501', 'ok', 'P0002', '42501', '42501']),
  (13, 'rpc hr_set_cv_keep', 'rpc',
       $q$select api.hr_set_cv_keep('a7000000-0000-0000-0000-0000000000c1'::uuid, true)$q$,
       array['42501', '42501', 'ok', 'P0002', '42501', '42501']),
  (14, 'rpc rate_limit_hit (bucket user)', 'rpc',
       $q$select api.rate_limit_hit('match', 'x', 50, 3600)$q$,
       array['42501', 'ok', 'ok', 'ok', 'ok', '42501']);

-- 4. Chạy toàn bộ ma trận ------------------------------------------------------------------------
insert into results
select format('ma trận %s [%s]', m.obj, p.key),
       pg_temp.as_probe(p.pg_role, p.claims, m.q, m.kind),
       m.exp[p.i]
  from mx m
 cross join pr p
 order by m.ord, p.i;

-- 5. Dọn dữ liệu thử nghiệm (xóa người dùng trước để cascade hồ sơ, rồi mới xóa công ty) -------------
delete from app.candidate_reviews where job_id = :mx_job;
delete from app.cvs where id = 'a7000000-0000-0000-0000-0000000000c1';
delete from core.jobs where id = :mx_job;
delete from auth.users where id::text like 'a7000000-0000-0000-0000-00000000000_';
delete from app.organizations where id in (
  'a7000000-0000-0000-0000-0000000000a1', 'a7000000-0000-0000-0000-0000000000b1');
delete from ops.rate_limits;

-- 6. Kết quả: in bảng và dừng CI nếu có bất kỳ ô nào FAIL ------------------------------------------
select test, got, expected, case when got = expected then 'PASS' else 'FAIL' end as status from results;

do $$
declare
  v_failed integer;
  v_total  integer;
begin
  select count(*), count(*) filter (where got is distinct from expected)
    into v_total, v_failed from results;
  if v_total <> 84 then
    raise exception 'Ma trận RLS cần đúng 84 ô, hiện có %', v_total;
  end if;
  if v_failed > 0 then
    raise exception '% ô trong ma trận RLS/RPC FAILED!', v_failed;
  end if;
end $$;
