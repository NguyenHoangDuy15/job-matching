\set ON_ERROR_STOP 1

-- =====================================================================
--  Bộ Kiểm thử Tự động (Automated Verification Suite) cho:
--  1. Authentication (Đăng ký, Đăng nhập, Đăng xuất, Thu hồi phiên)
--  2. Authorization & RBAC 3 Vai trò (seeker, hr, admin) + RLS 2 lớp
--  3. Chống tự nâng quyền (Privilege Escalation) & Khóa tài khoản tức thì
--  4. Tìm kiếm Tiếng Việt không dấu, Khử trùng & Bảng tổng hợp Gold
--
--  CHỈ chạy trên DB dùng một lần (CI, máy cá nhân): file này tạo user và dữ liệu giả.
--  KHÔNG chạy trên Supabase cloud.
-- =====================================================================

-- 1. Seed danh mục tham chiếu & nguồn thu thập (idempotent: chạy độc lập hoặc sau seed_reference_data.sql đều an toàn)
insert into ref.provinces (code, name, name_unaccent, kind, region) values
  (1, 'Hà Nội', 'ha noi', 'thanh_pho', 'Bắc'),
  (79, 'TP. Hồ Chí Minh', 'tp ho chi minh', 'thanh_pho', 'Nam')
on conflict (code) do nothing;

insert into ref.province_legacy (alias_norm, province_code) values
  ('binh duong', 79), ('sai gon', 79), ('hn', 1)
on conflict (alias_norm) do nothing;

insert into ref.skill_categories (id, name) values
  (1, 'Language'), (2, 'Data & Cloud')
on conflict (id) do nothing;

insert into ref.skills (slug, name, category_id) values
  ('python', 'Python', 1),
  ('sql', 'SQL', 1),
  ('airflow', 'Airflow', 2)
on conflict (slug) do nothing;

insert into ref.job_families (id, name) values
  (0, 'Tất cả'), (1, 'Data/AI')
on conflict (id) do nothing;

insert into ops.sources (id, code, name, base_url, method, is_enabled) values
  (1, 'vnw', 'VietnamWorks', 'https://www.vietnamworks.com', 'jsonld', true)
on conflict (id) do nothing;

-- 2. Seed người dùng qua auth.users (Trigger on_auth_user_created tự sinh app.profiles & audit_log)
insert into auth.users (id, email, raw_user_meta_data) values
  ('00000000-0000-0000-0000-00000000000a', 'seeker@x.vn', '{"full_name":"Nguyễn Ứng Viên"}'::jsonb),
  ('00000000-0000-0000-0000-00000000000b', 'hra@x.vn',    '{"full_name":"Trần HR A"}'::jsonb),
  ('00000000-0000-0000-0000-00000000000c', 'hrb@x.vn',    '{"full_name":"Lê HR B"}'::jsonb),
  ('00000000-0000-0000-0000-00000000000d', 'admin@x.vn',  '{"full_name":"Phạm Admin"}'::jsonb),
  ('00000000-0000-0000-0000-00000000000e', 'hr_applicant@companyc.vn', '{"full_name":"Hoàng HR Mới","requested_role":"hr","company_name":"Công ty C","work_email":"hr_applicant@companyc.vn"}'::jsonb),
  ('00000000-0000-0000-0000-00000000000f', 'seeker2@x.vn', '{"full_name":"Đỗ Ứng Viên B"}'::jsonb);

insert into app.organizations (id, name) values
  ('10000000-0000-0000-0000-00000000000a', 'Công ty A'),
  ('10000000-0000-0000-0000-00000000000b', 'Công ty B');

update app.profiles set role = 'hr', org_id = '10000000-0000-0000-0000-00000000000a' where user_id = '00000000-0000-0000-0000-00000000000b';
update app.profiles set role = 'hr', org_id = '10000000-0000-0000-0000-00000000000b' where user_id = '00000000-0000-0000-0000-00000000000c';
update app.profiles set role = 'admin' where user_id = '00000000-0000-0000-0000-00000000000d';

-- 3. Seed dữ liệu công việc & hồ sơ CV
insert into core.companies (name, name_norm) values ('FPT Software', 'fpt software');
insert into core.jobs (title, title_norm, company_id, job_family_id, requirements, apply_url, valid_through, first_seen_at, salary_min_vnd, salary_max_vnd) values
  ('Lập trình viên Python (Data Engineer)', 'lap trinh vien python', 1, 1, 'Thành thạo Python, SQL, Airflow', 'https://www.vietnamworks.com/x-1-jd', current_date + 20, date_trunc('week', current_date) - interval '2 days', 25000000, 40000000),
  ('Java Backend Developer', 'java backend developer', 1, null, 'Java, Spring', 'https://www.vietnamworks.com/x-2-jd', current_date - 1, date_trunc('week', current_date) - interval '2 days', null, null);
insert into core.jobs (origin, org_id, title, title_norm) values
  ('hr', '10000000-0000-0000-0000-00000000000a', 'JD nội bộ A', 'jd noi bo a'),
  ('hr', '10000000-0000-0000-0000-00000000000b', 'JD nội bộ B', 'jd noi bo b');

insert into core.job_locations values (1, 1, null);
insert into core.job_skills (job_id, skill_id, level) values
  (1, (select id from ref.skills where slug = 'python'),  'required'),
  (1, (select id from ref.skills where slug = 'sql'),     'required'),
  (1, (select id from ref.skills where slug = 'airflow'), 'preferred'),
  (3, (select id from ref.skills where slug = 'python'),  'required'),
  (4, (select id from ref.skills where slug = 'sql'),     'required');

-- Phiên bản điều khoản đã hết hiệu lực (cv-2026-11 đang hiệu lực do migration 0008 tạo)
insert into ref.cv_terms (version, published_at, retired_at, url) values
  ('cv-2026-01', date '2026-01-01', now() - interval '1 day', '/dieu-khoan/cv-2026-01')
on conflict (version) do nothing;

insert into app.cvs (owner_user_id, uploaded_by, storage_path, file_sha256, mime, size_bytes, consent_version) values
  ('00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-00000000000a', 'u/00000000-0000-0000-0000-00000000000a/cv1.pdf', '\x01', 'application/pdf', 1000, 'cv-2026-11'),
  ('00000000-0000-0000-0000-00000000000f', '00000000-0000-0000-0000-00000000000f', 'u/00000000-0000-0000-0000-00000000000f/cv-b.pdf', '\x03', 'application/pdf', 1000, 'cv-2026-11');
-- Kỹ năng trích từ CV của seeker A (để kiểm tra seeker B không đọc được app.cv_skills của A)
insert into app.cv_skills (cv_id, skill_id, evidence_level, evidence)
select c.id, (select id from ref.skills where slug = 'python'), 'strong', 'Dự án ETL bằng Python'
from app.cvs c where c.storage_path = 'u/00000000-0000-0000-0000-00000000000a/cv1.pdf';
insert into app.cvs (org_id, job_id, uploaded_by, storage_path, file_sha256, mime, size_bytes, delete_after) values
  ('10000000-0000-0000-0000-00000000000a', 3, '00000000-0000-0000-0000-00000000000b', 'o/10000000-0000-0000-0000-00000000000a/3/c1.pdf', '\x02', 'application/pdf', 1000, current_date - 1);

insert into storage.objects (bucket_id, name) values
  ('cvs', 'u/00000000-0000-0000-0000-00000000000a/cv1.pdf'),
  ('cvs', 'o/10000000-0000-0000-0000-00000000000a/3/c1.pdf'),
  ('cvs', 'u/00000000-0000-0000-0000-00000000000f/cv-b.pdf');

-- 4. Bảng lưu kết quả kiểm thử
create temp table results(test text, got text, expected text);
grant all on results to anon, authenticated;

-- Test nhóm 0: Bucket 'cvs' được migration tạo đúng cấu hình (S3-T01)
insert into results select 'bucket cvs: private, 5MB, pdf/docx only',
  (select (not public
           and file_size_limit = 5242880
           and allowed_mime_types @> array['application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document']
           and cardinality(allowed_mime_types) = 2)::text
   from storage.buckets where id = 'cvs'),
  'true';

-- Test nhóm 1: Đăng ký tự động, Trigger Login & Custom Access Token Hook
insert into results select 'trigger created 6 profiles on register', count(*)::text, '6' from app.profiles;
insert into results select 'hr applicant auto-created pending_hr request', count(*)::text, '1' from app.hr_requests where user_id = '00000000-0000-0000-0000-00000000000e' and status = 'pending';
insert into results select 'jwt hook injects hr role & org_id',
  (public.custom_access_token_hook('{"user_id":"00000000-0000-0000-0000-00000000000b","claims":{"sub":"00000000-0000-0000-0000-00000000000b"}}'::jsonb)->'claims'->>'user_role'),
  'hr';

-- Mô phỏng Supabase Auth cập nhật last_sign_in_at khi người dùng đăng nhập
update auth.users set last_sign_in_at = now() where id = '00000000-0000-0000-0000-00000000000a';
insert into results select 'on_auth_user_login trigger increments login_count',
  (select (login_count = 1 and last_login_at is not null)::text from app.profiles where user_id = '00000000-0000-0000-0000-00000000000a'),
  'true';

-- Test nhóm 2: Khách (anon)
set role anon; set request.jwt.claims = '{}';
insert into results select 'anon sees crawled jobs only', count(*)::text, '2' from core.jobs;
insert into results select 'v_open_jobs hides expired job', count(*)::text, '1' from api.v_open_jobs;
insert into results select 'search unaccent "lap trinh vien" + Hà Nội', count(*)::text, '1' from api.search_jobs(q=>'lap trinh vien', provinces=>array[1]::smallint[]);
insert into results select 'search hides expired java', count(*)::text, '0' from api.search_jobs(q=>'java');
insert into results select 'v_job_detail: open crawled only', count(*)::text, '1' from api.v_job_detail;
insert into results select 'v_job_detail: province name', coalesce((select provinces[1] from api.v_job_detail limit 1), 'null'), 'Hà Nội';
-- anon không được cấp SELECT trên app.cvs (schema chỉ grant cho authenticated) → bị từ chối ngay ở tầng quyền.
do $$
declare
  v_rows bigint;
begin
  select count(*) into v_rows from app.cvs;
  insert into results values ('anon cannot read cvs', v_rows::text || ' rows readable', 'denied');
exception when insufficient_privilege then
  insert into results values ('anon cannot read cvs', 'denied', 'denied');
end $$;
insert into results select 'anon sees skills of crawled jobs only', count(*)::text, '3' from core.job_skills;
reset role;

-- Test nhóm 3: Người tìm việc (seeker) — Login, xem hồ sơ, Logout, chống tự nâng quyền
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'seeker sees own cv', count(*)::text, '1' from app.cvs;
insert into results select 'seeker sees 0 hr jobs', count(*)::text, '0' from core.jobs where origin='hr';
insert into results select 'seeker storage files', count(*)::text, '1' from storage.objects;
insert into results select 'seeker no ops', count(*)::text, '0' from ops.crawl_runs;
insert into results select 'seeker profiles visible', count(*)::text, '1' from app.profiles;

-- Kiểm tra Logout RPC & Audit log
select api.logout_user(true);
insert into results select 'seeker logout timestamp recorded via api.get_my_profile()',
  (select (last_logout_at is not null)::text from api.get_my_profile()),
  'true';

-- Kiểm tra chống tự nâng quyền (Privilege Escalation Block)
do $$
declare
  v_req_id bigint;
  v_rows   int;
begin
  begin
    update app.profiles set role = 'admin' where user_id = auth.uid();
    insert into results values ('seeker cannot self-promote column', 'UPDATED', 'denied');
  exception when insufficient_privilege then
    insert into results values ('seeker cannot self-promote column', 'denied', 'denied');
  end;
  begin
    perform api.admin_set_role(auth.uid(), 'admin');
    insert into results values ('seeker cannot call admin_set_role', 'ok', 'denied');
  exception when insufficient_privilege then
    insert into results values ('seeker cannot call admin_set_role', 'denied', 'denied');
  end;
  -- Seeker tạo yêu cầu HR và thử tự UPDATE status = 'approved' → 0023 bỏ quyền ghi trực tiếp, phải bị chặn
  v_req_id := api.request_hr_account('Công ty Tự Phong', 'https://tuphong.vn', 'seeker@tuphong.vn', 'HR');
  begin
    update app.hr_requests set status = 'approved' where id = v_req_id;
    insert into results values ('seeker cannot self-approve own hr_request', 'UPDATED', 'denied');
  exception when insufficient_privilege then
    insert into results values ('seeker cannot self-approve own hr_request', 'denied', 'denied');
  end;
end $$;
reset role;

-- Test nhóm 3b (S3-T01, US-11): Seeker B không đọc / sửa / xóa / ghi đè được CV và file của seeker A
-- Giả định B đã biết cv_id của A (lộ qua URL/log) để thử ghi trực tiếp
select set_config('test.cv_a', id::text, false) from app.cvs where storage_path = 'u/00000000-0000-0000-0000-00000000000a/cv1.pdf';
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'seekerB sees only own cv', string_agg(storage_path, ','), 'u/00000000-0000-0000-0000-00000000000f/cv-b.pdf' from app.cvs;
insert into results select 'seekerB cannot read A cv_skills', count(*)::text, '0' from app.cv_skills;
insert into results select 'seekerB sees only own storage file', string_agg(name, ','), 'u/00000000-0000-0000-0000-00000000000f/cv-b.pdf' from storage.objects;
insert into results select 'seekerB cannot open A file by exact path', count(*)::text, '0'
  from storage.objects where bucket_id = 'cvs' and name = 'u/00000000-0000-0000-0000-00000000000a/cv1.pdf';
do $$
declare
  v_rows int;
begin
  -- Sửa / xóa CV và file của A: RLS lọc hết dòng → 0 dòng bị ảnh hưởng
  update app.cvs set is_primary = true where owner_user_id = '00000000-0000-0000-0000-00000000000a';
  get diagnostics v_rows = row_count;
  insert into results values ('seekerB cannot update A cv row', v_rows::text, '0');

  delete from app.cvs where owner_user_id = '00000000-0000-0000-0000-00000000000a';
  get diagnostics v_rows = row_count;
  insert into results values ('seekerB cannot delete A cv row', v_rows::text, '0');

  delete from storage.objects where name = 'u/00000000-0000-0000-0000-00000000000a/cv1.pdf';
  get diagnostics v_rows = row_count;
  insert into results values ('seekerB cannot delete A file', v_rows::text, '0');

  -- Tải file vào thư mục của A, hoặc ra ngoài thư mục u/{uid}/ → bị chặn bởi WITH CHECK
  begin
    insert into storage.objects (bucket_id, name) values ('cvs', 'u/00000000-0000-0000-0000-00000000000a/evil.pdf');
    insert into results values ('seekerB cannot upload into A folder', 'inserted', 'denied');
  exception when insufficient_privilege then
    insert into results values ('seekerB cannot upload into A folder', 'denied', 'denied');
  end;
  begin
    insert into storage.objects (bucket_id, name) values ('cvs', 'cv-root.pdf');
    insert into results values ('seekerB cannot upload outside u/{uid}/', 'inserted', 'denied');
  exception when insufficient_privilege then
    insert into results values ('seekerB cannot upload outside u/{uid}/', 'denied', 'denied');
  end;

  -- Tạo bản ghi CV đứng tên A → bị chặn
  begin
    insert into app.cvs (owner_user_id, uploaded_by, storage_path, file_sha256, mime, size_bytes)
    values ('00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-00000000000f',
            'u/00000000-0000-0000-0000-00000000000a/fake.pdf', '\x04', 'application/pdf', 1000);
    insert into results values ('seekerB cannot insert cv owned by A', 'inserted', 'denied');
  exception when insufficient_privilege then
    insert into results values ('seekerB cannot insert cv owned by A', 'denied', 'denied');
  end;

  -- Biết (đoán) được cv_id của A rồi gắn thêm kỹ năng vào CV đó → bị chặn
  begin
    insert into app.cv_skills (cv_id, skill_id, evidence_level)
    values (current_setting('test.cv_a')::uuid, (select id from ref.skills where slug = 'sql'), 'user_added');
    insert into results values ('seekerB cannot add skill to A cv', 'inserted', 'denied');
  exception when insufficient_privilege then
    insert into results values ('seekerB cannot add skill to A cv', 'denied', 'denied');
  end;
end $$;
reset role;

-- Chạy với quyền superuser: dữ liệu của A vẫn nguyên vẹn sau các lần thử của B
insert into results select 'A cv + file + skills intact after B attempts',
  (select count(*) from app.cvs where owner_user_id = '00000000-0000-0000-0000-00000000000a' and not is_primary)::text || '/' ||
  (select count(*) from storage.objects where name like 'u/00000000-0000-0000-0000-00000000000a/%')::text || '/' ||
  (select count(*) from app.cv_skills s join app.cvs c on c.id = s.cv_id where c.owner_user_id = '00000000-0000-0000-0000-00000000000a')::text,
  '1/1/1';

-- Test nhóm 3c (S3-T02, US-11): Consent khi tải CV, xóa CV = xóa file + mọi dữ liệu liên quan
-- CV mới của seeker B: id b2…01, file u/{B}/b2…01.pdf, sha256 = 'ab' x 32
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into storage.objects (bucket_id, name) values
  ('cvs', 'u/00000000-0000-0000-0000-00000000000f/b2000000-0000-0000-0000-000000000001.pdf');
select api.register_cv('b2000000-0000-0000-0000-000000000001',
                       'u/00000000-0000-0000-0000-00000000000f/b2000000-0000-0000-0000-000000000001.pdf',
                       repeat('ab', 32), 'application/pdf', 2000, 'cv-2026-11');
insert into results select 'register_cv stores consent version + DB time',
  (consent_version = 'cv-2026-11' and consent_at between now() - interval '1 minute' and now() + interval '1 minute')::text,
  'true'
  from api.v_my_cvs where id = 'b2000000-0000-0000-0000-000000000001';
insert into results select 'anyone can read current terms', string_agg(version, ','), 'cv-2026-11' from api.v_cv_terms_current;

do $$
declare
  v_ok boolean;
begin
  -- Thiếu consent / điều khoản hết hạn / phiên bản lạ / đường dẫn vào thư mục người khác
  begin
    perform api.register_cv('b2000000-0000-0000-0000-000000000002', 'u/00000000-0000-0000-0000-00000000000f/b2000000-0000-0000-0000-000000000002.pdf',
                            repeat('c2', 32), 'application/pdf', 1000, null);
    insert into results values ('register_cv rejects missing consent', 'accepted', 'rejected');
  exception when check_violation then
    insert into results values ('register_cv rejects missing consent', 'rejected', 'rejected');
  end;
  begin
    perform api.register_cv('b2000000-0000-0000-0000-000000000003', 'u/00000000-0000-0000-0000-00000000000f/b2000000-0000-0000-0000-000000000003.pdf',
                            repeat('c3', 32), 'application/pdf', 1000, 'cv-2026-01');
    insert into results values ('register_cv rejects retired terms version', 'accepted', 'rejected');
  exception when check_violation then
    insert into results values ('register_cv rejects retired terms version', 'rejected', 'rejected');
  end;
  begin
    perform api.register_cv('b2000000-0000-0000-0000-000000000004', 'u/00000000-0000-0000-0000-00000000000f/b2000000-0000-0000-0000-000000000004.pdf',
                            repeat('c4', 32), 'application/pdf', 1000, 'cv-9999');
    insert into results values ('register_cv rejects unknown terms version', 'accepted', 'rejected');
  exception when check_violation then
    insert into results values ('register_cv rejects unknown terms version', 'rejected', 'rejected');
  end;
  begin
    perform api.register_cv('b2000000-0000-0000-0000-000000000005', 'u/00000000-0000-0000-0000-00000000000a/b2000000-0000-0000-0000-000000000005.pdf',
                            repeat('c5', 32), 'application/pdf', 1000, 'cv-2026-11');
    insert into results values ('register_cv rejects path in another user folder', 'accepted', 'rejected');
  exception when invalid_parameter_value then
    insert into results values ('register_cv rejects path in another user folder', 'rejected', 'rejected');
  end;
  -- Ghi thẳng vào app.cvs (bỏ qua RPC) mà không có consent → constraint chặn
  begin
    insert into app.cvs (owner_user_id, uploaded_by, storage_path, file_sha256, mime, size_bytes)
    values (auth.uid(), auth.uid(), 'u/00000000-0000-0000-0000-00000000000f/raw.pdf', '\xc6', 'application/pdf', 1000);
    insert into results values ('direct insert without consent rejected', 'accepted', 'rejected');
  exception when check_violation then
    insert into results values ('direct insert without consent rejected', 'rejected', 'rejected');
  end;

  -- Consent không sửa được sau khi tạo (kể cả chủ CV)
  update app.cvs set consent_at = timestamptz '2020-01-01', consent_version = null
   where id = 'b2000000-0000-0000-0000-000000000001';
  select (consent_version = 'cv-2026-11' and consent_at > timestamptz '2026-01-01') into v_ok
    from app.cvs where id = 'b2000000-0000-0000-0000-000000000001';
  insert into results values ('consent is immutable after upload', v_ok::text, 'true');
end $$;
reset role;

-- Dữ liệu sinh ra từ CV b2…01 (worker chạy bằng service_role nên seed bằng superuser)
insert into app.cv_skills (cv_id, skill_id, evidence_level)
  values ('b2000000-0000-0000-0000-000000000001', (select id from ref.skills where slug = 'sql'), 'strong');
insert into app.cv_chunks (cv_id, section, chunk_no, content, embedding, model)
  values ('b2000000-0000-0000-0000-000000000001', 'experience', 0, 'đoạn đã che PII',
          ('[' || array_to_string(array_fill(0, array[1024]), ',') || ']')::extensions.halfvec, 'test');
insert into app.match_requests (kind, requester_id, cv_id, weights, engine_version)
  values ('seeker_topn', '00000000-0000-0000-0000-00000000000f', 'b2000000-0000-0000-0000-000000000001', '{}', 'test');
insert into app.explanations (cv_hash, jd_hash, model, body) values
  (decode(repeat('ab', 32), 'hex'), '\x01', 'test', 'giải thích cho CV b2…01'),
  ('\x01', '\x01', 'test', 'giải thích cho CV của A');      -- của CV khác, phải còn lại

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
do $$
declare
  v_deleted boolean;
  v_rows    int;
begin
  -- Xóa dòng trước khi xóa file → từ chối (không được để file mồ côi)
  begin
    perform api.delete_cv('b2000000-0000-0000-0000-000000000001');
    insert into results values ('delete_cv refuses while file still in Storage', 'deleted', 'refused');
  exception when object_not_in_prerequisite_state then
    insert into results values ('delete_cv refuses while file still in Storage', 'refused', 'refused');
  end;

  -- B không xóa được CV của A dù biết id
  insert into results values ('seekerB delete_cv on A cv returns false',
                              api.delete_cv(current_setting('test.cv_a')::uuid)::text, 'false');

  -- Luồng đúng: web xóa file qua Storage API rồi gọi api.delete_cv
  delete from storage.objects
   where bucket_id = 'cvs' and name = 'u/00000000-0000-0000-0000-00000000000f/b2000000-0000-0000-0000-000000000001.pdf';
  get diagnostics v_rows = row_count;
  v_deleted := api.delete_cv('b2000000-0000-0000-0000-000000000001');
  insert into results values ('seekerB deletes own file then cv', v_rows::text || '/' || v_deleted::text, '1/true');
end $$;
reset role;

-- Kiểm tra bằng superuser: không còn dòng nào gắn với CV đã xóa
insert into results select 'deleted cv leaves no rows or file',
  concat_ws('/',
    (select count(*) from app.cvs           where id    = 'b2000000-0000-0000-0000-000000000001'),
    (select count(*) from app.cv_skills     where cv_id = 'b2000000-0000-0000-0000-000000000001'),
    (select count(*) from app.cv_chunks     where cv_id = 'b2000000-0000-0000-0000-000000000001'),
    (select count(*) from app.match_requests where cv_id = 'b2000000-0000-0000-0000-000000000001'),
    (select count(*) from app.explanations  where cv_hash = decode(repeat('ab', 32), 'hex')),
    (select count(*) from storage.objects   where name like '%b2000000-0000-0000-0000-000000000001%')),
  '0/0/0/0/0/0';
insert into results select 'delete keeps cache of other cvs', count(*)::text, '1' from app.explanations where cv_hash = '\x01';
insert into results select 'audit cv_deleted: actor B, id only, no file path',
  (select (count(*) = 1 and bool_and(actor_id = '00000000-0000-0000-0000-00000000000f' and actor_role = 'seeker' and detail is null))::text
     from app.audit_log where action = 'cv_deleted' and entity = 'cv' and entity_id = 'b2000000-0000-0000-0000-000000000001')
  || '/' ||
  (select count(*) from app.audit_log where entity_id like 'u/%b2000000-0000-0000-0000-000000000001%')::text,
  'true/0';

-- Test nhóm 4: HR Công ty A & HR Công ty B (Cô lập dữ liệu đa tổ chức)
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'hrA sees own hr job', count(*)::text, '1' from core.jobs where origin='hr';
insert into results select 'hrA sees own candidate cv', count(*)::text, '1' from app.cvs;
insert into results select 'hrA skills of B job hidden', count(*)::text, '0' from core.job_skills where job_id=4;
insert into results select 'hrA storage files', count(*)::text, '1' from storage.objects;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
insert into results select 'hrB cannot see A cv', count(*)::text, '0' from app.cvs;
reset role;

-- Test nhóm 5: Admin duyệt HR, khóa tài khoản, và kiểm chứng tài khoản bị khóa bị chặn tức thì
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'admin sees all jobs', count(*)::text, '4' from core.jobs;
insert into results select 'admin cannot read CVs (least privilege)', count(*)::text, '0' from app.cvs;
insert into results select 'admin sees all 6 profiles', count(*)::text, '6' from app.profiles;

-- Admin duyệt yêu cầu HR của user E
select api.admin_review_hr_request(
  (select id from app.hr_requests where user_id = '00000000-0000-0000-0000-00000000000e' limit 1),
  true,
  'Đã xác minh email công ty C'
);
insert into results select 'admin approved HR request promotes user E to hr',
  (select role::text from app.profiles where user_id = '00000000-0000-0000-0000-00000000000e'),
  'hr';

-- Admin khóa tài khoản seeker A
select api.admin_set_account_status('00000000-0000-0000-0000-00000000000a', 'locked', 'Vi phạm điều khoản');
reset role;

-- Seeker A (dù vẫn cầm JWT cũ có account_status='active') thử đọc CV sau khi bị Admin khóa → RLS chặn tức thì!
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'locked seeker blocked immediately from reading own CV', count(*)::text, '0' from app.cvs;
reset role;

-- Mở khóa lại cho Seeker A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
select api.admin_set_account_status('00000000-0000-0000-0000-00000000000a', 'active', null);
reset role;

-- Test nhóm 5b (S3-D05, US-12): API đọc CV gọi RPC bằng JWT người dùng; RLS chặn CV người khác
select set_config('test.cv_a', id::text, false) from app.cvs where storage_path = 'u/00000000-0000-0000-0000-00000000000a/cv1.pdf';
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
do $$
declare v_state text;
begin
  begin
    perform api.claim_cv_parse(current_setting('test.cv_a')::uuid);
    insert into results values ('seekerB cannot claim A cv for parsing', 'claimed', 'P0002');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('seekerB cannot claim A cv for parsing', v_state, 'P0002');
  end;
  begin
    perform api.save_cv_profile(current_setting('test.cv_a')::uuid, 'x', '{}', 1, 'x', '[]', 'v');
    insert into results values ('seekerB cannot save profile into A cv', 'saved', '55000');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('seekerB cannot save profile into A cv', v_state, '55000');
  end;
end $$;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'seeker claims own cv for parsing', storage_path, 'u/00000000-0000-0000-0000-00000000000a/cv1.pdf'
  from api.claim_cv_parse(current_setting('test.cv_a')::uuid);
do $$
declare v_state text;
begin
  perform api.claim_cv_parse(current_setting('test.cv_a')::uuid);
  insert into results values ('second claim while parsing is refused', 'claimed', '55P03');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('second claim while parsing is refused', v_state, '55P03');
end $$;
-- Lưu hồ sơ: python (đã có dòng máy tạo) + java; slug lạ bị bỏ
insert into results select 'seeker saves own cv profile (skills written)',
  api.save_cv_profile(current_setting('test.cv_a')::uuid, '[HỌ_TÊN] Backend', '{"skills":["Java"]}', 2.46, 'Backend Developer',
    '[{"skill_id":"python","evidence_level":"strong","evidence":"ETL bằng Python","years":2.0},
      {"skill_id":"java","evidence_level":"listed","evidence":"Java"},
      {"skill_id":"khong-co-slug-nay","evidence_level":"strong","evidence":"x"}]', 'test')::text,
  '2';
insert into results select 'saved cv is parsed with years and title',
  parse_status || '|' || years_exp::text || '|' || target_title, 'parsed|2.5|Backend Developer'
  from app.cvs where id = current_setting('test.cv_a')::uuid;
-- Người dùng tự thêm docker; đọc lại CV không được ghi đè dòng tự thêm
insert into app.cv_skills (cv_id, skill_id, evidence_level, confirmed)
  values (current_setting('test.cv_a')::uuid, (select id from ref.skills where slug = 'docker'), 'user_added', true);
select api.claim_cv_parse(current_setting('test.cv_a')::uuid);
select api.save_cv_profile(current_setting('test.cv_a')::uuid, 't', '{}', 1, 't',
  '[{"skill_id":"docker","evidence_level":"listed","evidence":"Docker"},
    {"skill_id":"python","evidence_level":"listed","evidence":"Python"}]', 'test');
insert into results select 're-parse keeps user_added skill', evidence_level::text, 'user_added'
  from app.cv_skills where cv_id = current_setting('test.cv_a')::uuid
   and skill_id = (select id from ref.skills where slug = 'docker');
-- java của lần đọc trước bị xóa, python ghi lại theo lần đọc mới
insert into results select 're-parse replaces machine skills', string_agg(r.slug || ':' || s.evidence_level, ','), 'python:listed'
  from app.cv_skills s join ref.skills r on r.id = s.skill_id
 where s.cv_id = current_setting('test.cv_a')::uuid and not s.confirmed;
-- File lỗi: parse_status = failed + mã lỗi
select api.claim_cv_parse(current_setting('test.cv_a')::uuid);
select api.fail_cv_parse(current_setting('test.cv_a')::uuid, 'ocr_required');
insert into results select 'failed parse records error code', parse_status || '|' || parse_error, 'failed|ocr_required'
  from app.cvs where id = current_setting('test.cv_a')::uuid;
reset role;

-- Test nhóm 5b (S3-H02, S3-H03, migration 0010): xác nhận kỹ năng, sửa số năm / chức danh
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
select api.claim_cv_parse(current_setting('test.cv_a')::uuid);
do $$
declare v_state text;
begin
  perform api.confirm_cv_profile(current_setting('test.cv_a')::uuid, 1, 'x', '[]');
  insert into results values ('confirm refused while cv is parsing', 'saved', '55000');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('confirm refused while cv is parsing', v_state, '55000');
end $$;
select api.save_cv_profile(current_setting('test.cv_a')::uuid, 't', '{}', 2, 'Backend Developer',
  '[{"skill_id":"python","evidence_level":"strong","evidence":"ETL bằng Python","years":2},
    {"skill_id":"sql","evidence_level":"listed","evidence":"SQL"}]', 'test');
insert into results select 'v_my_cv_skills lists own cv skills with names',
  string_agg(slug || ':' || name || ':' || evidence_level || ':' || confirmed, ',' order by slug),
  'docker:Docker:user_added:true,python:Python:strong:false,sql:SQL:listed:false'
  from api.v_my_cv_skills where cv_id = current_setting('test.cv_a')::uuid;
-- Giữ python + docker, tự thêm java, bỏ sql; số năm làm tròn 1 chữ số, chức danh bỏ khoảng trắng
insert into results select 'confirm returns skill count',
  api.confirm_cv_profile(current_setting('test.cv_a')::uuid, 3.25, '  Data Engineer  ',
    jsonb_build_array(
      jsonb_build_object('skill_id', (select id from ref.skills where slug = 'python')),
      jsonb_build_object('skill_id', (select id from ref.skills where slug = 'docker')),
      jsonb_build_object('skill_id', (select id from ref.skills where slug = 'java')),
      jsonb_build_object('skill_id', (select id from ref.skills where slug = 'java'))))::text,
  '3';
insert into results select 'confirm keeps, adds user_added, removes dropped',
  string_agg(slug || ':' || evidence_level || ':' || confirmed, ',' order by slug),
  'docker:user_added:true,java:user_added:true,python:strong:true'
  from api.v_my_cv_skills where cv_id = current_setting('test.cv_a')::uuid;
insert into results select 'confirm saves years, title, confirmed time',
  years_exp::text || '|' || target_title || '|' || (profile_confirmed_at is not null)::text, '3.3|Data Engineer|true'
  from api.v_my_cvs where id = current_setting('test.cv_a')::uuid;
-- null = giữ nguyên số năm và chức danh
select api.confirm_cv_profile(current_setting('test.cv_a')::uuid, null, null,
  (select jsonb_agg(jsonb_build_object('skill_id', skill_id)) from api.v_my_cv_skills
    where cv_id = current_setting('test.cv_a')::uuid));
insert into results select 'confirm with null years/title keeps them', years_exp::text || '|' || target_title, '3.3|Data Engineer'
  from api.v_my_cvs where id = current_setting('test.cv_a')::uuid;
-- Đọc lại CV: dòng đã xác nhận giữ nguyên, kỹ năng đã bỏ (sql) được máy gợi ý lại
select api.claim_cv_parse(current_setting('test.cv_a')::uuid);
select api.save_cv_profile(current_setting('test.cv_a')::uuid, 't', '{}', 2, 'Backend Developer',
  '[{"skill_id":"python","evidence_level":"listed","evidence":"Python"},
    {"skill_id":"sql","evidence_level":"listed","evidence":"SQL"}]', 'test');
insert into results select 're-parse keeps confirmed skills',
  string_agg(slug || ':' || evidence_level || ':' || confirmed, ',' order by slug),
  'docker:user_added:true,java:user_added:true,python:strong:true,sql:listed:false'
  from api.v_my_cv_skills where cv_id = current_setting('test.cv_a')::uuid;
insert into results select 're-parse keeps confirmed years/title', years_exp::text || '|' || target_title, '3.3|Data Engineer'
  from api.v_my_cvs where id = current_setting('test.cv_a')::uuid;
do $$
declare
  v_state text;
  v_case  record;
begin
  for v_case in
    select * from (values
      ('confirm rejects years > 60',      70::numeric, '[]'::jsonb),
      ('confirm rejects non-array skills', 1::numeric, '{"skill_id": 1}'::jsonb),
      ('confirm rejects slug as skill_id', 1::numeric, '[{"skill_id": "python"}]'::jsonb),
      ('confirm rejects missing skill_id', 1::numeric, '[{"id": 1}]'::jsonb),
      ('confirm rejects unknown skill',    1::numeric, '[{"skill_id": 999999999}]'::jsonb)
    ) t(name, years, skills)
  loop
    begin
      perform api.confirm_cv_profile(current_setting('test.cv_a')::uuid, v_case.years, null, v_case.skills);
      insert into results values (v_case.name, 'saved', '22023');
    exception when others then
      get stacked diagnostics v_state = returned_sqlstate;
      insert into results values (v_case.name, v_state, '22023');
    end;
  end loop;
end $$;
insert into results select 'rejected confirm changes nothing', count(*)::text || '|' || max(years_exp)::text, '4|3.3'
  from api.v_my_cv_skills s join api.v_my_cvs c on c.id = s.cv_id
 where s.cv_id = current_setting('test.cv_a')::uuid;
-- Từ điển cho ô gợi ý: gõ alias "reactjs" ra React; chỉ kỹ năng đang dùng
insert into results select 'v_skills finds React by alias reactjs', string_agg(name, ','), 'React'
  from api.v_skills where 'reactjs' = any (aliases);
insert into results select 'v_skills only active skills',
  ((select count(*) from api.v_skills) = (select count(*) from ref.skills where is_active))::text, 'true';
reset role;

-- Seeker B không xem / xác nhận được kỹ năng CV của A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'seekerB cannot read A cv skills via view', count(*)::text, '0'
  from api.v_my_cv_skills where cv_id = current_setting('test.cv_a')::uuid;
do $$
declare v_state text;
begin
  perform api.confirm_cv_profile(current_setting('test.cv_a')::uuid, 1, 'x', '[]');
  insert into results values ('seekerB cannot confirm A cv', 'saved', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('seekerB cannot confirm A cv', v_state, 'P0002');
end $$;
reset role;
insert into results select 'A skills intact after B confirm attempt', count(*)::text, '4'
  from app.cv_skills where cv_id = current_setting('test.cv_a')::uuid;

-- Tối đa 5 CV / người tìm việc; register_cv lưu tên tệp gốc (chỉ phần tên, bỏ thư mục)
insert into auth.users (id, email, raw_user_meta_data) values
  ('00000000-0000-0000-0000-000000000010', 'seeker3@x.vn', '{"full_name":"Vũ Ứng Viên C"}'::jsonb);
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-000000000010","user_role":"seeker","account_status":"active"}';
select api.register_cv('c3000000-0000-0000-0000-000000000001',
                       'u/00000000-0000-0000-0000-000000000010/c3000000-0000-0000-0000-000000000001.pdf',
                       repeat('d1', 32), 'application/pdf', 1000, 'cv-2026-11', E'C:\\Users\\vu\\CV Vũ C\t.pdf');
insert into results select 'register_cv stores original file name only', original_name, 'CV Vũ C.pdf'
  from api.v_my_cvs where id = 'c3000000-0000-0000-0000-000000000001';
select api.register_cv(('c3000000-0000-0000-0000-00000000000' || i)::uuid,
                       'u/00000000-0000-0000-0000-000000000010/c3000000-0000-0000-0000-00000000000' || i || '.pdf',
                       repeat('d' || i, 32), 'application/pdf', 1000, 'cv-2026-11')
  from generate_series(2, 5) i;
do $$
declare v_state text;
begin
  perform api.register_cv('c3000000-0000-0000-0000-000000000006',
                          'u/00000000-0000-0000-0000-000000000010/c3000000-0000-0000-0000-000000000006.pdf',
                          repeat('d6', 32), 'application/pdf', 1000, 'cv-2026-11');
  insert into results values ('register_cv rejects 6th cv', 'accepted', '53400');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('register_cv rejects 6th cv', v_state, '53400');
end $$;
insert into results select 'seeker keeps 5 cvs', count(*)::text, '5' from api.v_my_cvs;
reset role;

-- Test nhóm 5c (S4-D01/D02, migration 0012): role chỉ đọc matcher_ro cho API so khớp
-- Đoạn vector cho tin crawl #1 và JD nội bộ HR #3 (worker ghi bằng service_role → seed bằng superuser)
insert into core.job_chunks (job_id, section, chunk_no, content, embedding, model)
select j, 'summary', 0, 'đoạn thử',
       ('[' || array_to_string(array_fill(0.01::float4, array[1024]), ',') || ']')::extensions.halfvec,
       'test-model'
  from unnest(array[1, 3]) j
on conflict do nothing;
grant all on results to matcher_ro;  -- chỉ bảng tạm của bộ test
insert into results select 'matcher_ro logs in read-only',
  (select coalesce(array_to_string(rolconfig, ','), '') like '%default_transaction_read_only=on%'
     from pg_roles where rolname = 'matcher_ro')::text, 'true';
set role matcher_ro;
insert into results select 'matcher sees only crawled jobs',
  (select string_agg(distinct origin::text, ',') from core.jobs), 'crawled';
insert into results select 'matcher reads chunks of crawled jobs only',
  (select string_agg(job_id::text, ',' order by job_id) from core.job_chunks where model = 'test-model'), '1';
insert into results select 'matcher reads skills of crawled jobs only',
  (select count(*) from core.job_skills where job_id in (3, 4))::text, '0';
insert into results select 'matcher reads skill dictionary', ((select count(*) from ref.skills) > 0)::text, 'true';
do $$
declare
  v_state text;
  v_case  record;
begin
  for v_case in
    select * from (values
      ('matcher cannot read cvs',        'select count(*) from app.cvs'),
      ('matcher cannot read cv chunks',  'select count(*) from app.cv_chunks'),
      ('matcher cannot update jobs',     'update core.jobs set title = title where id = 1'),
      ('matcher cannot insert job skills',
       'insert into core.job_skills (job_id, skill_id, level) select 1, id, ''required'' from ref.skills limit 1')
    ) t(name, sql)
  loop
    begin
      execute v_case.sql;
      insert into results values (v_case.name, 'allowed', '42501');
    exception when others then
      get stacked diagnostics v_state = returned_sqlstate;
      insert into results values (v_case.name, v_state, '42501');
    end;
  end loop;
end $$;
reset role;

-- Test nhóm 5d (S4-D02, migration 0012): lưu / đọc vector đoạn CV bằng JWT người dùng
create temp table t_vec as
select jsonb_agg(0.25) as v1024, '[0.25, 0.5, 0.75]'::jsonb as v3 from generate_series(1, 1024);
grant select on t_vec to authenticated;
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'save_cv_chunks stores chunks',
  api.save_cv_chunks(current_setting('test.cv_a')::uuid, 'cf/baai/bge-m3',
    jsonb_build_array(
      jsonb_build_object('section', 'summary', 'chunk_no', 0, 'content', 'Data Engineer · Python', 'embedding', v1024),
      jsonb_build_object('section', 'experience', 'chunk_no', 0, 'content', 'ETL bằng Airflow', 'embedding', v1024)))::text,
  '2'
  from t_vec;
insert into results select 'get_cv_chunks returns 1024-dim vectors',
  count(*)::text || '|' || min(jsonb_array_length(embedding::jsonb))::text || '|' || min((embedding::jsonb ->> 0)::numeric)::text,
  '2|1024|0.25'
  from api.get_cv_chunks(current_setting('test.cv_a')::uuid, 'cf/baai/bge-m3');
insert into results select 'get_cv_chunks filters by model', count(*)::text, '0'
  from api.get_cv_chunks(current_setting('test.cv_a')::uuid, 'other-model');
-- Lưu lại (CV đọc lại / hồ sơ đổi): thay toàn bộ đoạn cũ
select api.save_cv_chunks(current_setting('test.cv_a')::uuid, 'cf/baai/bge-m3',
  jsonb_build_array(jsonb_build_object('section', 'summary', 'chunk_no', 0, 'content', 'Mới', 'embedding', v1024)))
  from t_vec;
insert into results select 'save_cv_chunks replaces old chunks', string_agg(section || ':' || content, ','), 'summary:Mới'
  from api.get_cv_chunks(current_setting('test.cv_a')::uuid, 'cf/baai/bge-m3');
do $$
declare
  v_state text;
  v_case  record;
  v1024   jsonb := (select v1024 from t_vec);
  v3      jsonb := (select v3 from t_vec);
begin
  for v_case in
    select * from (values
      ('save_cv_chunks rejects 3-dim vector', 'm',
       jsonb_build_array(jsonb_build_object('section', 's', 'chunk_no', 0, 'embedding', v3))),
      ('save_cv_chunks rejects non-array', 'm', '{"section": "s"}'::jsonb),
      ('save_cv_chunks rejects missing section', 'm',
       jsonb_build_array(jsonb_build_object('chunk_no', 0, 'embedding', v1024))),
      ('save_cv_chunks rejects missing model', '',
       jsonb_build_array(jsonb_build_object('section', 's', 'chunk_no', 0, 'embedding', v1024)))
    ) t(name, model, chunks)
  loop
    begin
      perform api.save_cv_chunks(current_setting('test.cv_a')::uuid, v_case.model, v_case.chunks);
      insert into results values (v_case.name, 'saved', '22023');
    exception when others then
      get stacked diagnostics v_state = returned_sqlstate;
      insert into results values (v_case.name, v_state, '22023');
    end;
  end loop;
end $$;
insert into results select 'rejected saves keep old chunks', count(*)::text, '1'
  from api.get_cv_chunks(current_setting('test.cv_a')::uuid, 'cf/baai/bge-m3');
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'seekerB cannot see A cv chunks', count(*)::text, '0'
  from app.cv_chunks where cv_id = current_setting('test.cv_a')::uuid;
do $$
declare
  v_state text;
begin
  begin
    perform * from api.get_cv_chunks(current_setting('test.cv_a')::uuid, 'cf/baai/bge-m3');
    insert into results values ('seekerB cannot read A chunks via RPC', 'read', 'P0002');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('seekerB cannot read A chunks via RPC', v_state, 'P0002');
  end;
  begin
    perform api.save_cv_chunks(current_setting('test.cv_a')::uuid, 'cf/baai/bge-m3', '[]');
    insert into results values ('seekerB cannot save chunks into A cv', 'saved', 'P0002');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('seekerB cannot save chunks into A cv', v_state, 'P0002');
  end;
end $$;
reset role;
insert into results select 'A chunks intact after B attempts', count(*)::text, '1'
  from app.cv_chunks where cv_id = current_setting('test.cv_a')::uuid;

set role anon; set request.jwt.claims = '{}';
do $$
declare v_state text;
begin
  perform api.save_cv_chunks(gen_random_uuid(), 'm', '[]');
  insert into results values ('anon cannot call save_cv_chunks', 'called', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('anon cannot call save_cv_chunks', v_state, '42501');
end $$;
reset role;

-- Test nhóm 5e (S3-H04, S3-H05, migration 0015): CV chính, hạn lưu, chuyển hướng tin đã gộp
-- Seeker D tải 3 CV: c4…01, c4…02, c4…03
insert into auth.users (id, email, raw_user_meta_data) values
  ('00000000-0000-0000-0000-000000000011', 'seeker4@x.vn', '{"full_name":"Mai Ứng Viên D"}'::jsonb);
insert into storage.objects (bucket_id, name) values
  ('cvs', 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000001.pdf'),
  ('cvs', 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000002.pdf'),
  ('cvs', 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000003.pdf');

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-000000000011","user_role":"seeker","account_status":"active"}';
select api.register_cv('c4000000-0000-0000-0000-000000000001', 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000001.pdf',
                       repeat('e1', 32), 'application/pdf', 1000, 'cv-2026-11', 'cv-1.pdf');
select api.register_cv('c4000000-0000-0000-0000-000000000002', 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000002.pdf',
                       repeat('e2', 32), 'application/pdf', 1000, 'cv-2026-11', 'cv-2.pdf');
select api.register_cv('c4000000-0000-0000-0000-000000000003', 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000003.pdf',
                       repeat('e3', 32), 'application/pdf', 1000, 'cv-2026-11', 'cv-3.pdf');
insert into results select 'register_cv: first cv becomes primary',
  string_agg(right(id::text, 2) || ':' || is_primary, ',' order by id), '01:true,02:false,03:false' from api.v_my_cvs;
insert into results select 'register_cv: delete_after = today + 30 in v_my_cvs',
  bool_and(delete_after = current_date + 30)::text, 'true' from api.v_my_cvs;
reset role;

-- Thứ tự tải cố định để kiểm "CV mới nhất còn lại"
update app.cvs set created_at = now() - interval '3 days' where id = 'c4000000-0000-0000-0000-000000000001';
update app.cvs set created_at = now() - interval '2 days' where id = 'c4000000-0000-0000-0000-000000000002';
update app.cvs set created_at = now() - interval '1 day'  where id = 'c4000000-0000-0000-0000-000000000003';

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-000000000011","user_role":"seeker","account_status":"active"}';
select api.set_primary_cv('c4000000-0000-0000-0000-000000000001');
select api.set_primary_cv('c4000000-0000-0000-0000-000000000002');
select api.set_primary_cv('c4000000-0000-0000-0000-000000000002');   -- bấm lại: không lỗi
insert into results select 'set_primary_cv moves primary, exactly one',
  string_agg(right(id::text, 2) || ':' || is_primary, ',' order by id), '01:false,02:true,03:false' from api.v_my_cvs;
do $$
begin
  begin
    perform api.set_primary_cv(current_setting('test.cv_a')::uuid);
    insert into results values ('seekerD cannot set A cv as primary', 'accepted', 'P0002');
  exception when no_data_found then
    insert into results values ('seekerD cannot set A cv as primary', 'P0002', 'P0002');
  end;
end $$;

-- Xóa CV chính (02) → CV mới nhất còn lại (03) thành CV chính
delete from storage.objects where name = 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000002.pdf';
select api.delete_cv('c4000000-0000-0000-0000-000000000002');
insert into results select 'deleting primary cv promotes newest remaining',
  string_agg(right(id::text, 2) || ':' || is_primary, ',' order by id), '01:false,03:true' from api.v_my_cvs;
-- Xóa CV thường → CV chính giữ nguyên
delete from storage.objects where name = 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000001.pdf';
select api.delete_cv('c4000000-0000-0000-0000-000000000001');
insert into results select 'deleting non-primary cv keeps primary',
  string_agg(right(id::text, 2) || ':' || is_primary, ',' order by id), '03:true' from api.v_my_cvs;
-- Xóa CV cuối cùng → không lỗi, không còn CV
delete from storage.objects where name = 'u/00000000-0000-0000-0000-000000000011/c4000000-0000-0000-0000-000000000003.pdf';
insert into results select 'deleting last cv works', api.delete_cv('c4000000-0000-0000-0000-000000000003')::text, 'true';
insert into results select 'no cv left after deleting last', count(*)::text, '0' from api.v_my_cvs;
reset role;

set role anon; set request.jwt.claims = '{}';
do $$
declare v_state text;
begin
  perform api.set_primary_cv(gen_random_uuid());
  insert into results values ('anon cannot call set_primary_cv', 'called', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('anon cannot call set_primary_cv', v_state, '42501');
end $$;
reset role;

-- CV người tìm việc quá hạn: chưa bị xóa (chưa có bước xóa file trong Storage), kiểm sau purge ở nhóm 6
update app.cvs set delete_after = current_date - 1
 where storage_path = 'u/00000000-0000-0000-0000-00000000000f/cv-b.pdf';

-- Test nhóm 5f (S4-D04, migration 0013): hồ sơ CV để so khớp + ghi một lượt Top N
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'get_cv_for_match returns own cv',
  (v ->> 'cv_id') || '|' || jsonb_typeof(v -> 'skills') || '|' || jsonb_typeof(v -> 'sections'),
  current_setting('test.cv_a') || '|array|object'
  from (select api.get_cv_for_match(current_setting('test.cv_a')::uuid) v) t;
select set_config('test.match_id', api.save_match(
  current_setting('test.cv_a')::uuid, 10, '{"provinces": [1]}', '{"K": 0.25, "M": 0.35, "E": 0.3, "X": 0.1}',
  'ranker-v1', 2, 812,
  '[{"rank": 1, "job_id": 1, "score": 82.4, "k": 0.9, "m": 0.75, "e": 0.88, "x": null,
     "gap": {"missing": ["spark"]}, "explanation": "Khớp 2/2 kỹ năng bắt buộc"}]')::text, false);
insert into results select 'save_match writes request', kind || '|' || top_n || '|' || engine_version || '|' || latency_ms,
  'seeker_topn|10|ranker-v1|812'
  from app.match_requests where id = current_setting('test.match_id')::bigint;
insert into results select 'save_match writes results (null component kept)',
  count(*)::text || '|' || min(score_h)::text || '|' || bool_and(x is null)::text, '1|82.40|true'
  from app.match_results where request_id = current_setting('test.match_id')::bigint;
do $$
declare
  v_state text;
  v_case  record;
begin
  for v_case in
    select * from (values
      ('save_match rejects more results than top_n', 1,
       '[{"rank": 1, "job_id": 1, "score": 50}, {"rank": 2, "job_id": 1, "score": 40}]'::jsonb, '22023'),
      ('save_match rejects hr job', 5, '[{"rank": 1, "job_id": 3, "score": 50}]'::jsonb, '22023'),
      ('save_match rejects unknown job', 5, '[{"rank": 1, "job_id": 999999, "score": 50}]'::jsonb, '22023'),
      ('save_match rejects top_n 0', 0, '[]'::jsonb, '22023'),
      ('save_match rejects score above 100', 5, '[{"rank": 1, "job_id": 1, "score": 101}]'::jsonb, '23514')
    ) t(name, top_n, res, expected)
  loop
    begin
      perform api.save_match(current_setting('test.cv_a')::uuid, v_case.top_n, '{}', '{}', 'ranker-v1',
                             2, 1, v_case.res);
      insert into results values (v_case.name, 'saved', v_case.expected);
    exception when others then
      get stacked diagnostics v_state = returned_sqlstate;
      insert into results values (v_case.name, v_state, v_case.expected);
    end;
  end loop;
end $$;
reset role;

-- 0014: hồ sơ + vector đoạn CV trong một lượt gọi
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'get_cv_match_input returns cv and chunks',
  (v ->> 'cv_id') || '|' || jsonb_array_length(v -> 'chunks')::text || '|'
    || jsonb_array_length((v -> 'chunks' -> 0 ->> 'embedding')::jsonb)::text,
  current_setting('test.cv_a') || '|1|1024'
  from (select api.get_cv_match_input(current_setting('test.cv_a')::uuid, 'cf/baai/bge-m3') v) t;
insert into results select 'get_cv_match_input filters chunks by model',
  jsonb_array_length(api.get_cv_match_input(current_setting('test.cv_a')::uuid, 'other') -> 'chunks')::text, '0';
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'seekerB cannot read A match results', count(*)::text, '0'
  from app.match_requests where id = current_setting('test.match_id')::bigint;
do $$
declare
  v_state text;
  v_case  record;
begin
  for v_case in
    select * from (values
      ('seekerB cannot get A cv for match',
       'select api.get_cv_for_match(current_setting(''test.cv_a'')::uuid)'),
      ('seekerB cannot get A cv match input',
       'select api.get_cv_match_input(current_setting(''test.cv_a'')::uuid, ''cf/baai/bge-m3'')'),
      ('seekerB cannot save match on A cv',
       'select api.save_match(current_setting(''test.cv_a'')::uuid, 5, ''{}'', ''{}'', ''v'', 1, 1, ''[]'')')
    ) t(name, sql)
  loop
    begin
      execute v_case.sql;
      insert into results values (v_case.name, 'allowed', 'P0002');
    exception when others then
      get stacked diagnostics v_state = returned_sqlstate;
      insert into results values (v_case.name, v_state, 'P0002');
    end;
  end loop;
end $$;
reset role;

set role anon; set request.jwt.claims = '{}';
do $$
declare v_state text;
begin
  perform api.save_match(gen_random_uuid(), 5, '{}', '{}', 'v', 1, 1, '[]');
  insert into results values ('anon cannot call save_match', 'called', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('anon cannot call save_match', v_state, '42501');
end $$;
reset role;

-- Test nhóm 5g (#678, migration 0016): lưu kỹ năng gợi ý của CV, đọc qua api.v_my_cvs
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
select api.claim_cv_parse(current_setting('test.cv_a')::uuid);
-- slug lạ và reason lạ bị bỏ; name lấy từ ref.skills; câu trích cắt còn 400 ký tự
select api.save_cv_profile(current_setting('test.cv_a')::uuid, 't', '{}', 2, 'Backend Developer',
  '[{"skill_id":"python","evidence_level":"strong","evidence":"Python"}]', 'test',
  jsonb_build_array(
    jsonb_build_object('skill_id', 'japanese', 'name', 'sai tên', 'reason', 'org_name',
                       'evidence', 'Thành viên Câu lạc bộ tiếng Nhật', 'highlight', jsonb_build_array(22, 32),
                       'section', 'activities'),
    jsonb_build_object('skill_id', 'khong-co-slug-nay', 'reason', 'org_name', 'evidence', 'x'),
    jsonb_build_object('skill_id', 'java', 'reason', 'ly-do-la', 'evidence', 'x'),
    jsonb_build_object('skill_id', 'english', 'reason', 'language_no_proficiency',
                       'evidence', repeat('a', 500), 'section', 'summary')));
insert into results select 'save_cv_profile stores filtered suggested_skills',
  string_agg((x ->> 'skill_id') || ':' || (x ->> 'name') || ':' || (x ->> 'reason'), ',' order by o),
  'japanese:Tiếng Nhật:org_name,english:Tiếng Anh:language_no_proficiency'
  from api.v_my_cvs v, jsonb_array_elements(v.suggested_skills) with ordinality as e(x, o)
 where v.id = current_setting('test.cv_a')::uuid;
insert into results select 'suggested evidence capped at 400 chars, highlight kept',
  (select max(length(x ->> 'evidence')) from jsonb_array_elements(suggested_skills) x)::text || '|' ||
  (suggested_skills -> 0 -> 'highlight')::text, '400|[22, 32]'
  from api.v_my_cvs where id = current_setting('test.cv_a')::uuid;
insert into results select 'suggestions are not saved as cv_skills', count(*)::text, '0'
  from app.cv_skills s join ref.skills r on r.id = s.skill_id
 where s.cv_id = current_setting('test.cv_a')::uuid and r.slug in ('japanese', 'english');
-- Gọi kiểu cũ 7 tham số (API chưa cập nhật) và tham số không phải mảng: gợi ý về []
select api.claim_cv_parse(current_setting('test.cv_a')::uuid);
select api.save_cv_profile(current_setting('test.cv_a')::uuid, 't', '{}', 2, 'Backend Developer', '[]', 'test');
insert into results select 'old 7-arg save resets suggestions', suggested_skills::text, '[]'
  from app.cvs where id = current_setting('test.cv_a')::uuid;
select api.claim_cv_parse(current_setting('test.cv_a')::uuid);
select api.save_cv_profile(current_setting('test.cv_a')::uuid, 't', '{}', 2, 'Backend Developer', '[]', 'test',
  '{"skill_id":"japanese"}');
insert into results select 'non-array suggestions stored as []', suggested_skills::text, '[]'
  from app.cvs where id = current_setting('test.cv_a')::uuid;
select api.claim_cv_parse(current_setting('test.cv_a')::uuid);
select api.save_cv_profile(current_setting('test.cv_a')::uuid, 't', '{}', 2, 'Backend Developer', '[]', 'test',
  '[{"skill_id":"japanese","reason":"org_name","evidence":"CLB tiếng Nhật"}]');
reset role;
-- Seeker B không thấy gợi ý trong CV của seeker A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'other seeker cannot read suggestions', count(*)::text, '0'
  from api.v_my_cvs where id = current_setting('test.cv_a')::uuid;
reset role;

-- Test nhóm 6: Bảng tổng hợp Gold & Dọn CV quá hạn
select mart.refresh_skill_weekly(date_trunc('week', current_date)::date);
select mart.refresh_region_salary(current_date);
select mart.refresh_system_daily();  -- mặc định: hôm nay theo giờ Việt Nam (0017)
insert into results select 'skill_weekly python share (2 tin mở, 1 có Python)', share::text, '0.5000'
  from mart.skill_weekly
  where skill_id = (select id from ref.skills where slug = 'python') and job_family_id = 0;
insert into results select 'region_salary hides salary when n < 20', (p50_vnd is null)::text, 'true' from mart.region_salary where province_code=1 and job_family_id=0;
insert into results select 'system_daily recorded logins_today', (logins_today >= 1)::text, 'true' from mart.system_daily where day = (now() at time zone 'Asia/Ho_Chi_Minh')::date;

-- (S4-T01, migration 0017) Ngày theo giờ Việt Nam, tin mới 24h, tin mở theo nguồn.
-- Tin a: đang mở, 2 nguồn (VietnamWorks thấy 2 giờ trước, TopCV thấy 30 giờ trước)
-- Tin b: đang mở, nguồn VietnamWorks đã ngừng đăng (is_active = false), thấy 30 giờ trước
-- Tin c: đã đóng, nguồn TopCV thấy 1 giờ trước
insert into core.jobs (title, title_norm, company_id, apply_url, first_seen_at) values
  ('S4T01 tin a', 's4t01 tin a', 1, 'https://s4t01.test/a', now() - interval '2 hours'),
  ('S4T01 tin b', 's4t01 tin b', 1, 'https://s4t01.test/b', now() - interval '30 hours'),
  ('S4T01 tin c', 's4t01 tin c', 1, 'https://s4t01.test/c', now() - interval '1 hour');
update core.jobs set status = 'closed', close_reason = 'gone', closed_at = now()
 where apply_url = 'https://s4t01.test/c';
insert into core.job_sources (source_id, source_job_id, job_id, url, first_seen_at, is_active)
select 1, 's4t01-a', id, apply_url, now() - interval '2 hours', true
  from core.jobs where apply_url = 'https://s4t01.test/a'
union all
select 4, 's4t01-a', id, apply_url || '-topcv', now() - interval '30 hours', true
  from core.jobs where apply_url = 'https://s4t01.test/a'
union all
select 1, 's4t01-b', id, apply_url, now() - interval '30 hours', false
  from core.jobs where apply_url = 'https://s4t01.test/b'
union all
select 4, 's4t01-c', id, apply_url, now() - interval '1 hour', true
  from core.jobs where apply_url = 'https://s4t01.test/c';
select mart.refresh_system_daily();
select set_config('test.vn_day', (now() at time zone 'Asia/Ho_Chi_Minh')::date::text, false);
insert into results select 'system_daily: VNW open (tin a; tin b nguồn ngừng đăng)', jobs_open::text, '1'
  from mart.system_daily_source where day = current_setting('test.vn_day')::date and source_id = 1;
insert into results select 'system_daily: VNW new 24h (tin a; tin b > 24h)', jobs_new_24h::text, '1'
  from mart.system_daily_source where day = current_setting('test.vn_day')::date and source_id = 1;
insert into results select 'system_daily: TopCV open (tin a; tin c đã đóng)', jobs_open::text, '1'
  from mart.system_daily_source where day = current_setting('test.vn_day')::date and source_id = 4;
insert into results select 'system_daily: TopCV new 24h (tin c; tin a > 24h)', jobs_new_24h::text, '1'
  from mart.system_daily_source where day = current_setting('test.vn_day')::date and source_id = 4;
insert into results select 'system_daily: mỗi nguồn một dòng', count(*)::text, (select count(*)::text from ops.sources)
  from mart.system_daily_source where day = current_setting('test.vn_day')::date;
insert into results select 'system_daily: jobs_open = đếm tay', m.jobs_open::text,
       (select count(*)::text from core.jobs where origin = 'crawled' and status = 'open'
          and (valid_through is null or valid_through >= current_setting('test.vn_day')::date))
  from mart.system_daily m where m.day = current_setting('test.vn_day')::date;
insert into results select 'system_daily: jobs_new_24h = đếm tay', m.jobs_new_24h::text,
       (select count(*)::text from core.jobs where origin = 'crawled'
          and first_seen_at > m.refreshed_at - interval '24 hours' and first_seen_at <= m.refreshed_at)
  from mart.system_daily m where m.day = current_setting('test.vn_day')::date;
insert into results select 'system_daily: users theo vai trò = đếm tay',
       m.users_seeker || '/' || m.users_hr || '/' || m.users_admin,
       (select count(*) filter (where role = 'seeker' and status <> 'locked') || '/' ||
               count(*) filter (where role = 'hr' and status = 'active') || '/' ||
               count(*) filter (where role = 'admin' and status = 'active') from app.profiles)
  from mart.system_daily m where m.day = current_setting('test.vn_day')::date;
insert into results select 'system_daily: matches = đếm tay', m.matches::text,
       (select count(*)::text from app.match_requests
         where (created_at at time zone 'Asia/Ho_Chi_Minh')::date = m.day)
  from mart.system_daily m where m.day = current_setting('test.vn_day')::date;
-- Tin thấy lúc 00:30 giờ VN (= 17:30 UTC hôm trước) phải tính vào ngày VN đó:
-- jobs_new của ngày tăng đúng 1 (cách tính theo ngày UTC cũ sẽ không tăng)
select set_config('test.jobs_new_before', jobs_new::text, false)
  from mart.system_daily where day = current_setting('test.vn_day')::date;
insert into core.jobs (title, title_norm, company_id, apply_url, first_seen_at) values
  ('S4T01 tin d', 's4t01 tin d', 1, 'https://s4t01.test/d',
   (current_setting('test.vn_day')::date + time '00:30') at time zone 'Asia/Ho_Chi_Minh');
select mart.refresh_system_daily(current_setting('test.vn_day')::date);
insert into results select 'system_daily: tin 00:30 giờ VN tính vào ngày VN', jobs_new::text,
       (current_setting('test.jobs_new_before')::int + 1)::text
  from mart.system_daily where day = current_setting('test.vn_day')::date;
delete from core.jobs where apply_url like 'https://s4t01.test/%';
-- Chỉ admin đọc được bảng theo nguồn
set role anon; set request.jwt.claims = '{}';
do $$ begin
  perform 1 from mart.system_daily_source;
  insert into results values ('system_daily_source: anon không có quyền', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('system_daily_source: anon không có quyền', 'bị chặn', 'bị chặn');
end $$;
reset role;
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'system_daily_source: seeker không đọc được', count(*)::text, '0' from mart.system_daily_source;
reset role;
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'system_daily_source: admin đọc được', count(*)::text, (select count(*)::text from ops.sources)
  from mart.system_daily_source where day = current_setting('test.vn_day')::date;
reset role;
-- (S4-T02/T03, migration 0018) View admin: chỉ admin đọc được
insert into ops.crawl_runs (source_id, run_type, status, started_at, finished_at, http_errors, error_sample)
select (select id from ops.sources order by id limit 1), 'manual', 'failed',
       now() - interval '5 minutes', now(), 3, 'HTTP 503 Service Unavailable (s4t03 test)';
select set_config('test.run_id', id::text, false) from ops.crawl_runs where error_sample like '%(s4t03 test)';
insert into ops.quality_reports (run_id, schema_errors, details)
values (current_setting('test.run_id')::bigint, 2, '{"missing_title": 2}');

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'v_admin_crawl_runs: admin mở được lỗi của 1 lần chạy',
       count(*) filter (where error_sample = 'HTTP 503 Service Unavailable (s4t03 test)'
                          and http_errors = 3 and duration_s is not null
                          and schema_errors = 2 and quality_details ->> 'missing_title' = '2')::text, '1'
  from api.v_admin_crawl_runs where id = current_setting('test.run_id')::bigint;
insert into results select 'v_admin_system_daily: admin đọc được hôm nay', (count(*) >= 1)::text, 'true'
  from api.v_admin_system_daily where day = current_setting('test.vn_day')::date;
insert into results select 'v_admin_system_daily_source: admin đọc đủ nguồn', count(*)::text,
       (select count(*)::text from ops.sources)
  from api.v_admin_system_daily_source where day = current_setting('test.vn_day')::date;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'v_admin_crawl_runs: seeker không đọc được', count(*)::text, '0' from api.v_admin_crawl_runs;
insert into results select 'v_admin_system_daily: seeker không đọc được', count(*)::text, '0' from api.v_admin_system_daily;
insert into results select 'v_admin_system_daily_source: seeker không đọc được', count(*)::text, '0'
  from api.v_admin_system_daily_source;
reset role;

set role anon; set request.jwt.claims = '{}';
do $$ begin
  perform 1 from api.v_admin_crawl_runs;
  insert into results values ('v_admin_crawl_runs: anon không có quyền', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('v_admin_crawl_runs: anon không có quyền', 'bị chặn', 'bị chặn');
end $$;
do $$ begin
  perform 1 from api.v_admin_system_daily;
  insert into results values ('v_admin_system_daily: anon không có quyền', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('v_admin_system_daily: anon không có quyền', 'bị chặn', 'bị chặn');
end $$;
do $$ begin
  perform 1 from api.v_admin_system_daily_source;
  insert into results values ('v_admin_system_daily_source: anon không có quyền', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('v_admin_system_daily_source: anon không có quyền', 'bị chặn', 'bị chặn');
end $$;
reset role;
delete from ops.crawl_runs where id = current_setting('test.run_id')::bigint;

insert into results select 'purge expired hr cv', app.purge_expired_cvs()::text, '1';
insert into results select 'purge keeps expired seeker cv (no Storage cleanup yet)', count(*)::text, '1'
  from app.cvs where storage_path = 'u/00000000-0000-0000-0000-00000000000f/cv-b.pdf';

-- (S3-H05, migration 0015) Chạy sau bảng tổng hợp để tin gộp thêm không làm lệch số tuần.
-- Tin 1 giữ lại, tin TopCV trùng bị gộp vào; link cũ của tin bị gộp phải chuyển về tin 1
insert into core.jobs (title, title_norm, company_id, apply_url)
values ('Lập trình viên Python (Data Engineer)', 'lap trinh vien python', 1, 'https://www.topcv.vn/x-1-dup');
select set_config('test.dup_job', id::text, false) from core.jobs where apply_url = 'https://www.topcv.vn/x-1-dup';
select core.merge_jobs(1, current_setting('test.dup_job')::bigint);
select set_config('test.dup_pid',  public_id::text, false) from core.jobs where id = current_setting('test.dup_job')::bigint;
select set_config('test.keep_pid', public_id::text, false) from core.jobs where id = 1;

set role anon; set request.jwt.claims = '{}';
insert into results select 'job_redirect: merged job -> kept job',
  api.job_redirect(current_setting('test.dup_pid')::uuid)::text, current_setting('test.keep_pid');
insert into results select 'job_redirect: job not merged -> null',
  coalesce(api.job_redirect(current_setting('test.keep_pid')::uuid)::text, 'null'), 'null';
insert into results select 'job_redirect: unknown id -> null',
  coalesce(api.job_redirect(gen_random_uuid())::text, 'null'), 'null';
reset role;

-- Test nhóm 7 (S4-H05, migration 0021): việc đã lưu + lịch sử gợi ý của người tìm việc
-- Tin 1 đang mở; tin 2 status open nhưng quá hạn nộp (valid_through = hôm qua); tin 3 là JD của HR.
select set_config('test.job2_pid', public_id::text, false) from core.jobs where id = 2;
select set_config('test.hr_pid',   public_id::text, false) from core.jobs where id = 3;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'save_job: lưu mới trả true', api.save_job(current_setting('test.keep_pid')::uuid)::text, 'true';
insert into results select 'save_job: lưu lại trả false (không nhân đôi)', api.save_job(current_setting('test.keep_pid')::uuid)::text, 'false';
insert into results select 'save_job: tin quá hạn vẫn lưu được', api.save_job(current_setting('test.job2_pid')::uuid)::text, 'true';
-- Tin đã gộp: lưu public_id cũ → lưu tin được giữ lại (đã lưu ở trên nên false)
insert into results select 'save_job: tin đã gộp lưu vào tin giữ lại', api.save_job(current_setting('test.dup_pid')::uuid)::text, 'false';
insert into results select 'v_my_saved_jobs: 2 tin, cờ mở/đóng đúng',
  string_agg(title || ':' || is_open::text, ',' order by title),
  'Java Backend Developer:false,Lập trình viên Python (Data Engineer):true'
  from api.v_my_saved_jobs;
insert into results select 'v_my_saved_jobs: có công ty, hạn nộp, saved_at',
  bool_and(company_name = 'FPT Software' and valid_through is not null and saved_at is not null)::text, 'true'
  from api.v_my_saved_jobs;
do $$
declare
  v_state text;
  v_case  record;
begin
  for v_case in
    select * from (values
      ('save_job: JD của HR bị từ chối', current_setting('test.hr_pid')::uuid),
      ('save_job: tin không tồn tại bị từ chối', gen_random_uuid())
    ) t(name, pid)
  loop
    begin
      perform api.save_job(v_case.pid);
      insert into results values (v_case.name, 'saved', 'P0002');
    exception when others then
      get stacked diagnostics v_state = returned_sqlstate;
      insert into results values (v_case.name, v_state, 'P0002');
    end;
  end loop;
end $$;
insert into results select 'unsave_job: bỏ lưu trả true', api.unsave_job(current_setting('test.job2_pid')::uuid)::text, 'true';
insert into results select 'unsave_job: bỏ lần nữa trả false', api.unsave_job(current_setting('test.job2_pid')::uuid)::text, 'false';
insert into results select 'v_my_saved_jobs: còn 1 tin sau khi bỏ lưu', count(*)::text, '1' from api.v_my_saved_jobs;

-- Lịch sử: lượt Top N ghi ở nhóm 5f (1 kết quả, x null)
insert into results select 'v_my_match_history: lượt 5f có kết quả theo rank',
  concat_ws('|', top_n, filters ->> 'provinces', result_count, results -> 0 ->> 'rank',
            results -> 0 ->> 'public_id', results -> 0 ->> 'score_h', coalesce(results -> 0 ->> 'x', 'null')),
  concat_ws('|', 10, '[1]', 1, 1, current_setting('test.keep_pid'), '82.40', 'null')
  from api.v_my_match_history where id = current_setting('test.match_id')::bigint;
reset role;

-- Người khác không thấy dữ liệu của A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'v_my_saved_jobs: seekerB không thấy tin A đã lưu', count(*)::text, '0' from api.v_my_saved_jobs;
insert into results select 'unsave_job: seekerB không bỏ lưu được tin của A',
  api.unsave_job(current_setting('test.keep_pid')::uuid)::text, 'false';
insert into results select 'v_my_match_history: seekerB không thấy lượt của A', count(*)::text, '0'
  from api.v_my_match_history where id = current_setting('test.match_id')::bigint;
reset role;

-- Chỉ 10 lượt gần nhất (seed bằng superuser như worker), lượt hr_rank không lẫn vào
insert into app.match_requests (kind, requester_id, cv_id, top_n, weights, engine_version, created_at)
select 'seeker_topn', '00000000-0000-0000-0000-00000000000a', current_setting('test.cv_a')::uuid, 5, '{}', 'test',
       now() + make_interval(mins => g)
  from generate_series(1, 11) g;
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'v_my_match_history: tối đa 10 lượt, mới nhất trước, lượt rỗng có results []',
  count(*)::text || '|' || (array_agg(result_count order by created_at desc))[1]::text || '|'
    || (array_agg(results::text order by created_at desc))[1]
    || '|' || bool_and(id <> current_setting('test.match_id')::bigint)::text,
  '10|0|[]|true'
  from api.v_my_match_history;
reset role;

-- Tài khoản bị khóa và anon bị chặn
update app.profiles set status = 'locked' where user_id = '00000000-0000-0000-0000-00000000000a';
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"locked"}';
do $$
declare v_state text;
begin
  perform api.save_job(current_setting('test.keep_pid')::uuid);
  insert into results values ('save_job: tài khoản bị khóa bị chặn', 'saved', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('save_job: tài khoản bị khóa bị chặn', v_state, '42501');
end $$;
insert into results select 'v_my_saved_jobs + history: tài khoản bị khóa thấy 0 dòng',
  (select count(*) from api.v_my_saved_jobs)::text || '|' || (select count(*) from api.v_my_match_history)::text, '0|0';
reset role;
update app.profiles set status = 'active' where user_id = '00000000-0000-0000-0000-00000000000a';

set role anon; set request.jwt.claims = '{}';
do $$
declare v_state text;
begin
  perform api.save_job(current_setting('test.keep_pid')::uuid);
  insert into results values ('save_job: anon không gọi được', 'called', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('save_job: anon không gọi được', v_state, '42501');
end $$;
do $$ begin
  perform 1 from api.v_my_saved_jobs;
  insert into results values ('v_my_saved_jobs: anon không có quyền', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('v_my_saved_jobs: anon không có quyền', 'bị chặn', 'bị chặn');
end $$;
do $$ begin
  perform 1 from api.v_my_match_history;
  insert into results values ('v_my_match_history: anon không có quyền', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('v_my_match_history: anon không có quyền', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- ===== S5-T01: cô lập dữ liệu theo công ty + luồng đăng ký HR (migration 0023) =====
-- Thêm ở cuối file để không đổi số JD mà các test phía trên đang đếm.
insert into core.jobs (origin, org_id, title, title_norm, is_draft)
values ('hr', '10000000-0000-0000-0000-00000000000b', 'JD nháp B', 'jd nhap b', true);

-- HR công ty A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S5 hrA: không thấy JD nào của công ty B (kể cả nháp)',
  (select count(*) from core.jobs where org_id = '10000000-0000-0000-0000-00000000000b')::text, '0';
insert into results select 'S5 hrA: chỉ thấy organization của mình',
  (select count(*) from app.organizations)::text, '1';
do $$ begin
  insert into core.jobs (origin, org_id, title, title_norm)
  values ('hr', '10000000-0000-0000-0000-00000000000b', 'JD giả B', 'jd gia b');
  insert into results values ('S5 hrA: không tạo được JD cho công ty B', 'tạo được', 'bị chặn');
exception when others then
  insert into results values ('S5 hrA: không tạo được JD cho công ty B', 'bị chặn', 'bị chặn');
end $$;
do $$
declare
  v_rows integer;
begin
  update core.jobs set title = title where org_id = '10000000-0000-0000-0000-00000000000b';
  get diagnostics v_rows = row_count;
  insert into results values ('S5 hrA: không sửa được JD của công ty B', v_rows::text, '0');
exception when insufficient_privilege then
  insert into results values ('S5 hrA: không sửa được JD của công ty B', '0', '0');
end $$;
reset role;

-- Seeker 2 gửi yêu cầu làm HR
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
do $$ begin
  perform api.request_hr_account('Công ty D', 'https://d.vn', 'hr@d.vn', 'HR');
  insert into results values ('S5 seeker gửi yêu cầu làm HR', 'ok', 'ok');
exception when others then
  insert into results values ('S5 seeker gửi yêu cầu làm HR', SQLERRM, 'ok');
end $$;
do $$ begin
  perform api.request_hr_account('Công ty D', 'https://d.vn', 'hr@d.vn', 'HR');
  insert into results values ('S5 gửi yêu cầu lần hai khi đang chờ duyệt', 'gửi được', 'HR_REQUEST_PENDING');
exception when others then
  insert into results values ('S5 gửi yêu cầu lần hai khi đang chờ duyệt', SQLERRM, 'HR_REQUEST_PENDING');
end $$;
reset role;

insert into results select 'S5 mỗi user chỉ có một yêu cầu pending',
  (select count(*) from app.hr_requests
    where user_id = '00000000-0000-0000-0000-00000000000f' and status = 'pending')::text, '1';

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
do $$
declare
  v_state text;
begin
  update app.profiles set role = 'hr' where user_id = auth.uid();
  insert into results values ('S5 seeker tự đổi role thành hr', 'đổi được', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S5 seeker tự đổi role thành hr', v_state, '42501');
end $$;
do $$
declare
  v_state text;
begin
  perform api.admin_review_hr_request(
    (select id from app.hr_requests where user_id = auth.uid() and status = 'pending' limit 1), true, null);
  insert into results values ('S5 seeker không tự duyệt được yêu cầu', 'duyệt được', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S5 seeker không tự duyệt được yêu cầu', v_state, '42501');
end $$;
insert into results select 'S5 v_admin_hr_requests: non-admin nhận 0 dòng',
  (select count(*) from api.v_admin_hr_requests)::text, '0';
do $$ begin
  insert into app.hr_requests (user_id, company_name, work_email, status)
  values (auth.uid(), 'Công ty E', 'hr@e.vn', 'approved');
  insert into results values ('S5 không ghi thẳng vào app.hr_requests', 'ghi được', 'bị chặn');
exception when others then
  insert into results values ('S5 không ghi thẳng vào app.hr_requests', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Admin
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'S5 v_admin_hr_requests: admin thấy yêu cầu',
  ((select count(*) from api.v_admin_hr_requests) > 0)::text, 'true';
do $$ begin
  perform api.admin_review_hr_request(
    (select id from app.hr_requests where user_id = '00000000-0000-0000-0000-00000000000e' limit 1), false, 'đảo kết quả');
  insert into results values ('S5 không duyệt lại yêu cầu đã duyệt', 'duyệt được', 'HR_REQUEST_ALREADY_REVIEWED');
exception when others then
  insert into results values ('S5 không duyệt lại yêu cầu đã duyệt', SQLERRM, 'HR_REQUEST_ALREADY_REVIEWED');
end $$;
reset role;

-- Anon
set role anon;
set request.jwt.claims = '{}';
do $$ begin
  perform 1 from api.v_admin_hr_requests;
  insert into results values ('S5 v_admin_hr_requests: anon không có quyền', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S5 v_admin_hr_requests: anon không có quyền', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Test nhóm 8 (S5-D01, migration 0022): chấm một JD — tin có sẵn hoặc JD dán (user_paste riêng tư)
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
select set_config('test.single_crawled', (api.save_single_match(
  current_setting('test.cv_a')::uuid, 1, null, '{"K": 0.25, "M": 0.35, "E": 0.3, "X": 0.1}',
  'ranker-v1.1', 2, 900,
  '{"score": 79.7, "k": 0.82, "m": 0.71, "e": 0.88, "x": null, "gap": {"missing": []},
    "explanation": "Khớp 4/5 kỹ năng bắt buộc"}') ->> 'request_id'), false);
insert into results select 'save_single_match (tin crawl) ghi seeker_single + 1 kết quả',
  r.kind || '|' || r.top_n || '|' || r.job_id || '|' || res.score_h || '|' || (res.x is null)::text,
  'seeker_single|1|1|79.70|true'
  from app.match_requests r join app.match_results res on res.request_id = r.id
 where r.id = current_setting('test.single_crawled')::bigint;
select set_config('test.single_paste', (api.save_single_match(
  current_setting('test.cv_a')::uuid, null,
  jsonb_build_object('title', 'Backend Developer (dán)', 'text', repeat('Yêu cầu Java Spring Boot. ', 20),
    'sha256', repeat('ab', 32), 'requirements', 'Java, Spring Boot', 'seniority', 'senior',
    'work_mode', 'hybrid', 'years_exp_min', 3),
  '{"K": 0.25}', 'ranker-v1.1', 2, 1200, '{"score": 64.1, "k": 0.5, "m": null, "e": 0.7, "x": 1}')
  ->> 'request_id'), false);
insert into results select 'save_single_match (JD dán) tạo tin user_paste của chính mình',
  j.origin || '|' || (j.owner_user_id = auth.uid())::text || '|' || j.seniority || '|' || j.work_mode
    || '|' || j.years_exp_min,
  'user_paste|true|senior|hybrid|3.0'
  from app.match_requests r join core.jobs j on j.id = r.job_id
 where r.id = current_setting('test.single_paste')::bigint;
-- Dán lại đúng nội dung (cùng sha256) → dùng lại tin cũ, không tạo tin mới
select api.save_single_match(current_setting('test.cv_a')::uuid, null,
  jsonb_build_object('title', 'Backend Developer (dán)', 'text', repeat('Yêu cầu Java Spring Boot. ', 20),
    'sha256', repeat('ab', 32)), '{}', 'ranker-v1.1', 2, 1, '{"score": 60}');
insert into results select 'save_single_match: dán lại cùng nội dung dùng lại tin', count(*)::text, '1'
  from core.jobs where origin = 'user_paste' and content_hash = decode(repeat('ab', 32), 'hex');
insert into results select 'get_single_match đọc lại lượt của mình (kèm văn bản JD dán)',
  (v ->> 'score') || '|' || (v -> 'job' ->> 'origin') || '|' || (v -> 'job' ->> 'jd_text' is not null)::text
    || '|' || coalesce(v -> 'job' ->> 'apply_url', 'null'),
  '64.10|user_paste|true|null'
  from (select api.get_single_match(current_setting('test.single_paste')::bigint) v) t;
insert into results select 'JD dán không có trong api.v_open_jobs', count(*)::text, '0'
  from api.v_open_jobs where title = 'Backend Developer (dán)';
do $$
declare
  v_state text;
  v_case  record;
begin
  for v_case in
    select * from (values
      ('save_single_match: thiếu cả tin lẫn JD', null::bigint, null::jsonb, '22023'),
      ('save_single_match: gửi cả tin lẫn JD', 1::bigint,
       '{"title": "x", "text": "x", "sha256": "00"}'::jsonb, '22023'),
      ('save_single_match: tin HR không chấm được', 3::bigint, null::jsonb, 'P0002'),
      ('save_single_match: sha256 sai định dạng', null::bigint,
       '{"title": "x", "text": "abc", "sha256": "zz"}'::jsonb, '22023')
    ) t(name, job, jd, expected)
  loop
    begin
      perform api.save_single_match(current_setting('test.cv_a')::uuid, v_case.job, v_case.jd, '{}',
                                    'ranker-v1.1', 2, 1, '{"score": 50}');
      insert into results values (v_case.name, 'saved', v_case.expected);
    exception when others then
      get stacked diagnostics v_state = returned_sqlstate;
      insert into results values (v_case.name, v_state, v_case.expected);
    end;
  end loop;
end $$;
reset role;
-- Người khác: không thấy tin dán, không đọc được lượt chấm, không ghi bằng CV của A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000f","user_role":"seeker","account_status":"active"}';
insert into results select 'seekerB không thấy JD dán của A', count(*)::text, '0'
  from core.jobs where origin = 'user_paste' and title = 'Backend Developer (dán)';
insert into results select 'seekerB không đọc được lượt chấm của A',
  coalesce(api.get_single_match(current_setting('test.single_paste')::bigint)::text, 'null'), 'null';
do $$
declare v_state text;
begin
  perform api.save_single_match(current_setting('test.cv_a')::uuid, 1, null, '{}', 'ranker-v1.1',
                                2, 1, '{"score": 50}');
  insert into results values ('seekerB không chấm bằng CV của A', 'saved', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('seekerB không chấm bằng CV của A', v_state, 'P0002');
end $$;
reset role;
set role anon; set request.jwt.claims = '{}';
do $$
declare v_state text;
begin
  perform api.get_single_match(1);
  insert into results values ('get_single_match: anon không gọi được', 'gọi được', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('get_single_match: anon không gọi được', v_state, '42501');
end $$;
reset role;

-- Test nhóm 9 (S5-D02, migration 0025): matcher_ro đọc % thị trường; hồ sơ CV có câu trích
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'get_cv_for_match trả khóa evidence cho từng kỹ năng',
  coalesce(bool_and(sk ? 'evidence'), true)::text, 'true'
  from jsonb_array_elements(api.get_cv_for_match(current_setting('test.cv_a')::uuid) -> 'skills') sk;
reset role;
set role matcher_ro;
do $$ begin
  perform count(*) from mart.skill_weekly;
  insert into results values ('matcher_ro đọc được mart.skill_weekly', 'đọc được', 'đọc được');
exception when insufficient_privilege then
  insert into results values ('matcher_ro đọc được mart.skill_weekly', 'bị chặn', 'đọc được');
end $$;
do $$ begin
  perform 1 from app.cv_skills limit 1;
  insert into results values ('matcher_ro vẫn không đọc app.cv_skills', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('matcher_ro vẫn không đọc app.cv_skills', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Test nhóm 10 (S5-D04, migration 0026): matcher_ro ghi cache / chi phí LLM, không hơn
set role matcher_ro;
do $$ begin
  insert into ops.llm_cache (content_hash, purpose, model, response_json)
  values (sha256('jd test'::bytea), 'jd_extract', 'gemini-test', '[]'::jsonb)
  on conflict do nothing;
  perform 1 from ops.llm_cache where purpose = 'jd_extract';
  insert into results values ('matcher_ro ghi + đọc ops.llm_cache (jd_extract)', 'được', 'được');
exception when insufficient_privilege then
  insert into results values ('matcher_ro ghi + đọc ops.llm_cache (jd_extract)', 'bị chặn', 'được');
end $$;
do $$ begin
  insert into ops.llm_cache (content_hash, purpose, model, response_json)
  values (sha256('cv test'::bytea), 'cv_extract', 'gemini-test', '[]'::jsonb);
  insert into results values ('matcher_ro không ghi cache purpose khác', 'ghi được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('matcher_ro không ghi cache purpose khác', 'bị chặn', 'bị chặn');
end $$;
do $$ begin
  insert into ops.llm_usage (purpose, model, input_tokens, output_tokens, cost_usd, cache_hit)
  values ('jd_extract', 'gemini-test', 300, 150, 0.0005, false);
  insert into results values ('matcher_ro ghi ops.llm_usage', 'được', 'được');
exception when insufficient_privilege then
  insert into results values ('matcher_ro ghi ops.llm_usage', 'bị chặn', 'được');
end $$;
do $$ begin
  perform count(*) from ops.llm_usage;
  insert into results values ('matcher_ro không đọc ops.llm_usage', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('matcher_ro không đọc ops.llm_usage', 'bị chặn', 'bị chặn');
end $$;
do $$ begin
  perform 1 from app.cvs limit 1;
  insert into results values ('matcher_ro (sau 0026) vẫn không đọc app.cvs', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('matcher_ro (sau 0026) vẫn không đọc app.cvs', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- (S7-H01, migration 0036) Địa phương & lương: số biết trước, nhóm nghề riêng 9.
--   Đà Nẵng (48): 25 tin lương 10, 11, …, 34 triệu (min = max) + 5 tin không ghi lương
--     → n_open 30, có lương 25, ghi lương 83,33%, P25 / P50 / P75 = 16 / 22 / 28 triệu
--       (percentile_cont: vị trí 1 + p × 24 → giá trị thứ 7, 13, 19).
--     Thêm 1 tin đã đóng và 1 tin hết hạn ở Đà Nẵng có lương: không được đếm.
--   Hải Phòng (31): 18 tin có cả min/max + 1 tin chỉ ghi "từ" → 19 tin có lương < 20 → ẩn P25–P75.
insert into ref.job_families (id, name) values (9, 'Test S6-H01') on conflict (id) do nothing;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, salary_min_vnd, salary_max_vnd)
select 'S7-H01 DN ' || g, 's7-h01 dn ' || g, 1, 9, 'https://example.com/s7h01/dn/' || g, (9 + g) * 1000000, (9 + g) * 1000000
  from generate_series(1, 25) g;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url)
select 'S7-H01 DN khong luong ' || g, 's7-h01 dn khong luong ' || g, 1, 9, 'https://example.com/s7h01/dn0/' || g
  from generate_series(1, 5) g;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, salary_min_vnd, salary_max_vnd, status, closed_at, close_reason)
values ('S7-H01 DN da dong', 's7-h01 dn da dong', 1, 9, 'https://example.com/s7h01/dong', 90000000, 90000000, 'closed', now(), 'gone');
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, salary_min_vnd, salary_max_vnd, valid_through)
values ('S7-H01 DN het han', 's7-h01 dn het han', 1, 9, 'https://example.com/s7h01/hethan', 90000000, 90000000, current_date - 1);
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, salary_min_vnd, salary_max_vnd)
select 'S7-H01 HP ' || g, 's7-h01 hp ' || g, 1, 9, 'https://example.com/s7h01/hp/' || g, 15000000, 25000000
  from generate_series(1, 18) g;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, salary_min_vnd)
values ('S7-H01 HP chi tu', 's7-h01 hp chi tu', 1, 9, 'https://example.com/s7h01/hp-tu', 20000000);
insert into core.job_locations (job_id, province_code)
select id, case when title like 'S7-H01 DN%' then 48 else 31 end from core.jobs where title like 'S7-H01 %';
select mart.refresh_region_salary(current_date);
insert into results select 'region_salary Đà Nẵng: n 30, có lương 25, 83,33%, P25/P50/P75 16/22/28 triệu',
  n_open || '|' || n_with_salary || '|' || disclosure_rate_pct || '|' || p25_vnd || '|' || p50_vnd || '|' || p75_vnd,
  '30|25|83.33|16000000|22000000|28000000'
  from mart.region_salary where snapshot_date = current_date and province_code = 48 and job_family_id = 9;
insert into results select 'region_salary Hải Phòng: 19 tin có lương (gồm tin chỉ ghi "từ") → ẩn lương',
  n_with_salary || '|' || (p25_vnd is null and p50_vnd is null and p75_vnd is null), '19|true'
  from mart.region_salary where snapshot_date = current_date and province_code = 31 and job_family_id = 9;
set role anon;
insert into results select 'anon đọc api.v_region_salary (tên tỉnh, P50)', province || '|' || p50_vnd, 'Đà Nẵng|22000000'
  from api.v_region_salary where province_code = 48 and job_family_id = 9;
do $$ begin
  perform mart.refresh_region_salary(current_date);
  insert into results values ('anon không chạy được refresh_region_salary', 'chạy được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('anon không chạy được refresh_region_salary', 'bị chặn', 'bị chặn');
end $$;
reset role;
delete from core.jobs where title like 'S7-H01 %';
delete from mart.region_salary where job_family_id = 9;

-- (S6-H03, migration 0030) Kỹ năng hay đi cùng: ví dụ DoD lift 6,25.
--   N = 100 tin đang mở (tin sẵn có của file test + tin đệm cho đủ 100), 16 tin cần A, 10 trong số đó cần B:
--   lift(A, B) = 10 × 100 / (16 × 10) = 6,25. C có ở 9 tin chung với A và B → dưới ngưỡng 10, không có dòng.
insert into ref.skills (slug, name, category_id) values
  ('s6h03_a', 'Kỹ năng A (test)', 1), ('s6h03_b', 'Kỹ năng B (test)', 1), ('s6h03_c', 'Kỹ năng C (test)', 1)
on conflict (slug) do nothing;
do $$
declare
  v_open integer;
begin
  select count(*) into v_open from core.jobs j
   where j.origin = 'crawled' and j.status = 'open' and (j.valid_through is null or j.valid_through >= current_date);
  if v_open > 84 then
    raise exception 'S6-H03: đã có % tin mở, không dựng được N = 100', v_open;
  end if;
  insert into core.jobs (title, title_norm, company_id, apply_url)
  select 'S6-H03 A ' || g, 's6-h03 a ' || g, 1, 'https://example.com/s6h03/a/' || g from generate_series(1, 16) g;
  insert into core.jobs (title, title_norm, company_id, apply_url)
  select 'S6-H03 dem ' || g, 's6-h03 dem ' || g, 1, 'https://example.com/s6h03/dem/' || g
    from generate_series(1, 100 - v_open - 16) g;
end $$;
insert into core.job_skills (job_id, skill_id, level)
select j.id, s.id, 'required'
  from (values ('s6h03_a', 16), ('s6h03_b', 10), ('s6h03_c', 9)) as k(slug, upto)
  join ref.skills s on s.slug = k.slug
  join generate_series(1, 16) g on g <= k.upto
  join core.jobs j on j.title = 'S6-H03 A ' || g;
select mart.refresh_skill_cooccurrence(current_date);
insert into results select 'lift(A, B) = 10·100 / (16·10) = 6,25',
  n_ab || '|' || n_a || '|' || n_b || '|' || n_total || '|' || lift, '10|16|10|100|6.250'
  from mart.skill_cooccurrence
 where period_start = current_date
   and skill_a = least((select id from ref.skills where slug = 's6h03_a'), (select id from ref.skills where slug = 's6h03_b'))
   and skill_b = greatest((select id from ref.skills where slug = 's6h03_a'), (select id from ref.skills where slug = 's6h03_b'));
insert into results select 'cặp dưới 10 JD chung (A, C: 9 tin) không có lift', count(*)::text, '0'
  from mart.skill_cooccurrence
 where period_start = current_date
   and skill_a in (select id from ref.skills where slug in ('s6h03_a', 's6h03_c'))
   and skill_b in (select id from ref.skills where slug in ('s6h03_a', 's6h03_c'));
set role anon;
insert into results select 'anon đọc api.v_skill_pairs hai chiều (A → B 62,5%, B → A 100%)',
  string_agg(skill_id || '>' || partner_id || ':' || lift || ':' || share_given_skill, ',' order by skill_id),
  's6h03_a>s6h03_b:6.250:0.6250,s6h03_b>s6h03_a:6.250:1.0000'
  from api.v_skill_pairs where skill_id in ('s6h03_a', 's6h03_b') and partner_id in ('s6h03_a', 's6h03_b');
do $$ begin
  perform mart.refresh_skill_cooccurrence(current_date);
  insert into results values ('anon không chạy được refresh_skill_cooccurrence', 'chạy được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('anon không chạy được refresh_skill_cooccurrence', 'bị chặn', 'bị chặn');
end $$;
reset role;
delete from mart.skill_cooccurrence
 where skill_a in (select id from ref.skills where slug like 's6h03_%')
    or skill_b in (select id from ref.skills where slug like 's6h03_%');
delete from core.job_skills where job_id in (select id from core.jobs where title like 'S6-H03 %');
delete from core.jobs where title like 'S6-H03 %';
delete from ref.skills where slug in ('s6h03_a', 's6h03_b', 's6h03_c');

-- (S6-H01, migration 0028) Kỹ năng theo tuần: ví dụ DoD Python 28,0% → 30,0%.
-- Tuần tính theo giờ Việt Nam như backfill_skill_weekly. Nhóm nghề riêng 9 để không lẫn số của các test khác; dữ liệu test xóa ở cuối khối.
--   Tuần trước: 50 tin mở (10 tin không Python đóng giữa tuần trước), 14 tin có Python → 14/50 = 28,0%.
--   Tuần này : 40 tin còn mở + 10 tin mới (1 có Python, 1 có Airflow)  → 15/50 = 30,0%, ΔShare +0,0200.
--   Airflow chỉ có ở tin mới: tuần trước Volume 0 → ΔShare = 1/50 (không phải null).
--   Một tin bị gộp (duplicate_of) có Python, mở cả hai tuần: không được đếm.
insert into ref.job_families (id, name) values (9, 'Test S6-H01') on conflict (id) do nothing;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, first_seen_at, status, closed_at, close_reason)
select 'S6-H01 tin ' || g, 's6-h01 tin ' || g, 1, 9, 'https://example.com/s6h01/' || g,
       date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh') - interval '7 days',
       case when g between 41 and 50 then 'closed'::core.job_status else 'open'::core.job_status end,
       case when g between 41 and 50 then date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh') - interval '4 days' end,
       case when g between 41 and 50 then 'gone' end
  from generate_series(1, 50) g;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, first_seen_at)
select 'S6-H01 tin moi ' || g, 's6-h01 tin moi ' || g, 1, 9, 'https://example.com/s6h01/moi/' || g,
       date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh') + interval '1 day'
  from generate_series(1, 10) g;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, first_seen_at, duplicate_of)
select 'S6-H01 tin trung', 's6-h01 tin trung', 1, 9, 'https://example.com/s6h01/trung',
       date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh') - interval '7 days', min(id)
  from core.jobs where title like 'S6-H01 tin %';
insert into core.job_skills (job_id, skill_id, level)
select j.id, (select id from ref.skills where slug = 'python'), 'required'
  from core.jobs j
 where j.title in (select 'S6-H01 tin ' || g from generate_series(1, 14) g)
    or j.title in ('S6-H01 tin moi 1', 'S6-H01 tin trung');
insert into core.job_skills (job_id, skill_id, level)
select j.id, (select id from ref.skills where slug = 'airflow'), 'required'
  from core.jobs j where j.title = 'S6-H01 tin moi 2';
select mart.backfill_skill_weekly(2);
insert into results select 'skill_weekly tuần trước: Python 14/50 = 28,0%',
  n_open || '|' || volume || '|' || share, '50|14|0.2800'
  from mart.skill_weekly
 where week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date - 7 and job_family_id = 9
   and skill_id = (select id from ref.skills where slug = 'python');
insert into results select 'skill_weekly tuần này: Python 15/50 = 30,0%, ΔShare +0,0200 (bỏ tin bị gộp)',
  n_open || '|' || volume || '|' || share || '|' || delta_share, '50|15|0.3000|0.0200'
  from mart.skill_weekly
 where week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date and job_family_id = 9
   and skill_id = (select id from ref.skills where slug = 'python');
insert into results select 'skill_weekly: kỹ năng tuần trước Volume 0 → ΔShare = Share tuần này',
  coalesce(delta_share::text, 'null'), '0.0200'
  from mart.skill_weekly
 where week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date and job_family_id = 9
   and skill_id = (select id from ref.skills where slug = 'airflow');
insert into results select 'skill_weekly: V < 10 → nhãn insufficient', trend_label, 'insufficient'
  from mart.skill_weekly
 where week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date and job_family_id = 9
   and skill_id = (select id from ref.skills where slug = 'airflow');
set role anon;
insert into results select 'anon đọc api.v_skill_weekly (số liệu công khai)', share::text, '0.3000'
  from api.v_skill_weekly
 where week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date and job_family_id = 9 and skill_id = 'python';
do $$ begin
  perform mart.backfill_skill_weekly(1);
  insert into results values ('anon không chạy được backfill_skill_weekly', 'chạy được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('anon không chạy được backfill_skill_weekly', 'bị chặn', 'bị chặn');
end $$;
reset role;
delete from core.job_skills where job_id in (select id from core.jobs where title like 'S6-H01 tin%');
delete from core.jobs where title like 'S6-H01 tin%' and duplicate_of is not null;
delete from core.jobs where title like 'S6-H01 tin%';
delete from mart.skill_weekly where job_family_id = 9;

-- (S6-H02, migration 0029) Wilson 95% + nhãn xu hướng: kiểm tay 5 kỹ năng, nhóm nghề riêng 9, N = 100 mỗi tuần.
--   Tuần trước: 100 tin "A" (đóng giữa tuần trước). Tuần này: 100 tin mới "B".
--   kỹ năng      V trước → V này   Wilson trước      Wilson này        nhãn
--   python        10 → 30         0,0552–0,1744     0,2189–0,3959     up (không chồng nhau)
--   sql           40 → 15         0,3094–0,4980     0,0931–0,2328     down
--   airflow       20 → 24         0,1334–0,2888     0,1669–0,3323     stable (chồng nhau)
--   s6h02_hiem    12 → 5                                              insufficient (V này < 10), ẩn khỏi api
--   s6h02_moi      5 → 25                                             insufficient (V trước < 10)
--   Cận trên 0,3959 chỉ đúng với z²/2 = 1,9208; hằng số cũ 1,92 cho 0,3958.
insert into ref.skills (slug, name, category_id) values
  ('s6h02_hiem', 'Kỹ năng hiếm (test)', 1), ('s6h02_moi', 'Kỹ năng mới (test)', 1)
on conflict (slug) do nothing;
insert into ref.job_families (id, name) values (9, 'Test S6-H01') on conflict (id) do nothing;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, first_seen_at, status, closed_at, close_reason)
select 'S6-H02 A ' || g, 's6-h02 a ' || g, 1, 9, 'https://example.com/s6h02/a/' || g,
       date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh') - interval '7 days', 'closed',
       date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh') - interval '4 days', 'gone'
  from generate_series(1, 100) g;
insert into core.jobs (title, title_norm, company_id, job_family_id, apply_url, first_seen_at)
select 'S6-H02 B ' || g, 's6-h02 b ' || g, 1, 9, 'https://example.com/s6h02/b/' || g,
       date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh') + interval '1 day'
  from generate_series(1, 100) g;
insert into core.job_skills (job_id, skill_id, level)
select j.id, s.id, 'required'
  from (values ('python', 10, 30), ('sql', 40, 15), ('airflow', 20, 24), ('s6h02_hiem', 12, 5), ('s6h02_moi', 5, 25))
       as k(slug, v_truoc, v_nay)
  join ref.skills s on s.slug = k.slug
  join generate_series(1, 100) g on true
  join core.jobs j on (j.title = 'S6-H02 A ' || g and g <= k.v_truoc)
                   or (j.title = 'S6-H02 B ' || g and g <= k.v_nay);
select mart.backfill_skill_weekly(2);
insert into results select 'Wilson 95%: python 30/100 = 0,2189–0,3959 (z²/2 = 1,9208)', ci_low || '|' || ci_high, '0.2189|0.3959'
  from mart.skill_weekly
 where week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date and job_family_id = 9
   and skill_id = (select id from ref.skills where slug = 'python');
insert into results select 'nhãn 5 kỹ năng kiểm tay (python, sql, airflow, hiếm, mới)',
  string_agg(s.slug || '=' || w.trend_label, ',' order by s.slug),
  'airflow=stable,python=up,s6h02_hiem=insufficient,s6h02_moi=insufficient,sql=down'
  from mart.skill_weekly w join ref.skills s on s.id = w.skill_id
 where w.week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date and w.job_family_id = 9;
set role anon;
insert into results select 'api.v_skill_weekly ẩn V < 10 (tuần này: hiếm V=5; tuần trước: mới V=5)',
  count(*) filter (where skill_id = 's6h02_hiem' and week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date)
  || '|' || count(*) filter (where skill_id = 's6h02_moi' and week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date - 7)
  || '|' || count(*) filter (where skill_id = 'python' and week_start = date_trunc('week', now() at time zone 'Asia/Ho_Chi_Minh')::date),
  '0|0|1'
  from api.v_skill_weekly where job_family_id = 9;
reset role;
delete from core.job_skills where job_id in (select id from core.jobs where title like 'S6-H02 %');
delete from core.jobs where title like 'S6-H02 %';
delete from mart.skill_weekly
 where job_family_id = 9 or skill_id in (select id from ref.skills where slug in ('s6h02_hiem', 's6h02_moi'));
delete from ref.skills where slug in ('s6h02_hiem', 's6h02_moi');

-- Test nhóm 11 (S5-T05, migration 0032): HR tạo / sửa / lưu JD kèm kỹ năng, cô lập theo công ty
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
select set_config('test.hr_job', (v ->> 'id'), false)
  from (select api.hr_save_job(null, 'JD test S5-T05', 'Mô tả', 'Yêu cầu', null, null, 2, 'junior',
                               'hybrid', null, 'draft',
                               jsonb_build_array(jsonb_build_object(
                                 'slug', (select slug from ref.skills order by id limit 1),
                                 'level', 'required'))) v) t;
insert into results select 'hr_save_job: HR A lưu nháp kèm 1 kỹ năng',
  jsonb_array_length(api.hr_get_job(current_setting('test.hr_job')::bigint) -> 'skills')::text, '1';
insert into results select 'hr_get_job: JD mới lưu là nháp',
  api.hr_get_job(current_setting('test.hr_job')::bigint) ->> 'ui_status', 'draft';
select api.hr_save_job(current_setting('test.hr_job')::bigint, 'JD test S5-T05', null, null, null,
                       null, null, null, null, null, 'publish', '[]'::jsonb);
insert into results select 'hr_save_job: đăng tuyển chuyển sang open',
  api.hr_get_job(current_setting('test.hr_job')::bigint) ->> 'ui_status', 'open';
do $$
declare
  v_state text;
  v_case  record;
begin
  for v_case in
    select * from (values
      ('hr_save_job: hành động không hợp lệ', 'JD x', 'delete', '22023'),
      ('hr_save_job: thiếu tiêu đề', '   ', 'draft', '22023')
    ) t(name, title, action, expected)
  loop
    begin
      perform api.hr_save_job(null, v_case.title, null, null, null, null, null, null, null, null,
                              v_case.action, '[]'::jsonb);
      insert into results values (v_case.name, 'saved', v_case.expected);
    exception when others then
      get stacked diagnostics v_state = returned_sqlstate;
      insert into results values (v_case.name, v_state, v_case.expected);
    end;
  end loop;
end $$;
reset role;
-- HR công ty B không đọc / sửa được JD của A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
do $$
declare v_state text;
begin
  perform api.hr_get_job(current_setting('test.hr_job')::bigint);
  insert into results values ('hr_get_job: HR B không đọc JD của A', 'đọc được', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('hr_get_job: HR B không đọc JD của A', v_state, 'P0002');
end $$;
do $$
declare v_state text;
begin
  perform api.hr_save_job(current_setting('test.hr_job')::bigint, 'Chiếm JD', null, null, null,
                          null, null, null, null, null, 'close', '[]'::jsonb);
  insert into results values ('hr_save_job: HR B không sửa JD của A', 'saved', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('hr_save_job: HR B không sửa JD của A', v_state, 'P0002');
end $$;
reset role;
-- Seeker không tạo được JD
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
do $$
declare v_state text;
begin
  perform api.hr_save_job(null, 'JD seeker', null, null, null, null, null, null, null, null,
                          'draft', '[]'::jsonb);
  insert into results values ('hr_save_job: seeker bị chặn', 'saved', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('hr_save_job: seeker bị chặn', v_state, '42501');
end $$;
reset role;

-- Test nhóm 12 (S5-T06, US-22): kiểm tra bổ sung cô lập HR A / HR B, api.v_hr_my_jobs và đặc quyền tối thiểu của admin
-- HR công ty A: chỉ thấy JD công ty A trên api.v_hr_my_jobs
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S5-T06 v_hr_my_jobs: hrA chỉ thấy JD của công ty A',
  (count(*) >= 2 and bool_and(org_id = '10000000-0000-0000-0000-00000000000a'))::text, 'true'
  from api.v_hr_my_jobs;
reset role;

-- HR công ty B: cô lập hoàn toàn với dữ liệu công ty A (v_hr_my_jobs, organizations, storage, job_skills, delete JD)
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
insert into results select 'S5-T06 v_hr_my_jobs: hrB chỉ thấy JD của công ty B',
  (count(*) >= 2 and bool_and(org_id = '10000000-0000-0000-0000-00000000000b'))::text, 'true'
  from api.v_hr_my_jobs;
insert into results select 'S5-T06 hrB: chỉ thấy organization của mình',
  count(*)::text || '/' || bool_and(id = '10000000-0000-0000-0000-00000000000b')::text, '1/true'
  from app.organizations;
insert into results select 'S5-T06 hrB: không thấy file CV ứng viên của công ty A',
  count(*)::text, '0'
  from storage.objects where name like 'o/10000000-0000-0000-0000-00000000000a/%';
insert into results select 'S5-T06 hrB: không thấy kỹ năng JD của công ty A',
  count(*)::text, '0'
  from core.job_skills where job_id = 3;
do $$
declare
  v_rows integer;
begin
  delete from core.jobs where org_id = '10000000-0000-0000-0000-00000000000a';
  get diagnostics v_rows = row_count;
  insert into results values ('S5-T06 hrB: không xóa được JD của công ty A', v_rows::text, '0');
exception when insufficient_privilege then
  insert into results values ('S5-T06 hrB: không xóa được JD của công ty A', '0', '0');
end $$;
reset role;

-- Seeker và Anon không xem được api.v_hr_my_jobs
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'S5-T06 v_hr_my_jobs: seeker nhận 0 dòng',
  count(*)::text, '0'
  from api.v_hr_my_jobs;
reset role;

set role anon;
set request.jwt.claims = '{}';
do $$ begin
  perform 1 from api.v_hr_my_jobs;
  insert into results values ('S5-T06 v_hr_my_jobs: anon không có quyền', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S5-T06 v_hr_my_jobs: anon không có quyền', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Admin: đặc quyền tối thiểu — không đọc được file CV trong Storage và kỹ năng CV
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'S5-T06 admin: không đọc được file CV trong storage.objects',
  count(*)::text, '0'
  from storage.objects;
insert into results select 'S5-T06 admin: không đọc được app.cv_skills',
  count(*)::text, '0'
  from app.cv_skills;
reset role;

-- Test nhóm 13 (S6-T01, migration 0033): HR tạo lô CV và đăng ký từng file, chống trùng & cô lập theo công ty
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
select set_config('test.hr_batch', (api.hr_create_cv_batch(3, 2) ->> 'id'), false);
insert into results select 'S6-T01 hr_create_cv_batch: HR A tạo lô cho JD công ty A',
  status || '|' || file_count::text, 'uploading|2'
  from app.cv_batches where id = current_setting('test.hr_batch')::uuid;
do $$
declare
  v_state text;
begin
  begin
    perform api.hr_create_cv_batch(3, 51);
    insert into results values ('S6-T01 hr_create_cv_batch: chặn quá 50 file', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S6-T01 hr_create_cv_batch: chặn quá 50 file', v_state, '22023');
  end;
  begin
    perform api.hr_create_cv_batch(4, 2);
    insert into results values ('S6-T01 hr_create_cv_batch: HR A không tạo lô cho JD công ty B', 'ok', 'P0002');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S6-T01 hr_create_cv_batch: HR A không tạo lô cho JD công ty B', v_state, 'P0002');
  end;
  -- Thiếu object trong Storage → từ chối (55000)
  begin
    perform api.hr_register_batch_cv(
      current_setting('test.hr_batch')::uuid,
      'c1000000-0000-0000-0000-000000000001'::uuid,
      'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000001.pdf',
      repeat('11', 32), 'application/pdf', 1200, 'cv1.pdf', 'cv-2026-11'
    );
    insert into results values ('S6-T01 hr_register_batch_cv: chặn khi chưa có file Storage', 'ok', '55000');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S6-T01 hr_register_batch_cv: chặn khi chưa có file Storage', v_state, '55000');
  end;
  -- Giả mạo đường dẫn sang org B → từ chối (22023)
  begin
    perform api.hr_register_batch_cv(
      current_setting('test.hr_batch')::uuid,
      'c1000000-0000-0000-0000-000000000001'::uuid,
      'o/10000000-0000-0000-0000-00000000000b/3/c1000000-0000-0000-0000-000000000001.pdf',
      repeat('11', 32), 'application/pdf', 1200, 'cv1.pdf', 'cv-2026-11'
    );
    insert into results values ('S6-T01 hr_register_batch_cv: chặn giả mạo path org B', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S6-T01 hr_register_batch_cv: chặn giả mạo path org B', v_state, '22023');
  end;
end $$;
-- Tải object Storage hợp lệ rồi đăng ký thành công
insert into storage.objects (bucket_id, name) values
  ('cvs', 'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000001.pdf'),
  ('cvs', 'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000002.pdf');
select api.hr_register_batch_cv(
  current_setting('test.hr_batch')::uuid,
  'c1000000-0000-0000-0000-000000000001'::uuid,
  'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000001.pdf',
  repeat('11', 32), 'application/pdf', 1200, 'ung_vien_1.pdf', 'cv-2026-11'
);
insert into results select 'S6-T01 hr_register_batch_cv: tạo app.cvs queued + delete_after +30 ngày',
  c.parse_status || '|' || (c.delete_after = current_date + 30)::text || '|' || b.status,
  'queued|true|processing'
  from app.cvs c join app.cv_batches b on b.id = c.batch_id
 where c.id = 'c1000000-0000-0000-0000-000000000001'::uuid;
-- Trùng file_sha256 trong cùng JD → 23505
do $$
declare v_state text;
begin
  perform api.hr_register_batch_cv(
    current_setting('test.hr_batch')::uuid,
    'c1000000-0000-0000-0000-000000000002'::uuid,
    'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000002.pdf',
    repeat('11', 32), 'application/pdf', 1200, 'ung_vien_1_copy.pdf', 'cv-2026-11'
  );
  insert into results values ('S6-T01 hr_register_batch_cv: chặn trùng sha256 trong cùng JD', 'ok', '23505');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T01 hr_register_batch_cv: chặn trùng sha256 trong cùng JD', v_state, '23505');
end $$;
reset role;

-- HR B không đọc được lô của A và không ghi CV vào lô của A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
insert into results select 'S6-T01 cv_batches: HR B không thấy lô của công ty A',
  count(*)::text, '0'
  from app.cv_batches where id = current_setting('test.hr_batch')::uuid;
do $$
declare v_state text;
begin
  perform api.hr_register_batch_cv(
    current_setting('test.hr_batch')::uuid,
    'c1000000-0000-0000-0000-000000000009'::uuid,
    'o/10000000-0000-0000-0000-00000000000b/3/c1000000-0000-0000-0000-000000000009.pdf',
    repeat('99', 32), 'application/pdf', 1200, 'x.pdf', 'cv-2026-11'
  );
  insert into results values ('S6-T01 hr_register_batch_cv: HR B không ghi vào lô của A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T01 hr_register_batch_cv: HR B không ghi vào lô của A', v_state, 'P0002');
end $$;
reset role;

-- Seeker không tạo lô và Admin không đọc app.cv_batches
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
do $$
declare v_state text;
begin
  perform api.hr_create_cv_batch(3, 1);
  insert into results values ('S6-T01 hr_create_cv_batch: seeker bị chặn', 'ok', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T01 hr_create_cv_batch: seeker bị chặn', v_state, '42501');
end $$;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'S6-T01 cv_batches: admin không đọc lô CV của công ty',
  count(*)::text, '0'
  from app.cv_batches;
reset role;

-- Test nhóm 14 (S6-T02, migration 0034): refresh_cv_batch_status chỉ dành cho server/worker
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
do $$ begin
  perform app.refresh_cv_batch_status(current_setting('test.hr_batch')::uuid);
  insert into results values ('S6-T02 refresh_cv_batch_status: HR không tự gọi được', 'gọi được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S6-T02 refresh_cv_batch_status: HR không tự gọi được', 'bị chặn', 'bị chặn');
end $$;
reset role;

set role anon;
set request.jwt.claims = '{}';
do $$ begin
  perform app.refresh_cv_batch_status(current_setting('test.hr_batch')::uuid);
  insert into results values ('S6-T02 refresh_cv_batch_status: anon không gọi được', 'gọi được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S6-T02 refresh_cv_batch_status: anon không gọi được', 'bị chặn', 'bị chặn');
end $$;
reset role;

insert into results select 'S6-T02 refresh_cv_batch_status: đang còn queued → processing',
  app.refresh_cv_batch_status(current_setting('test.hr_batch')::uuid), 'processing';

-- Test nhóm 15 (S6-T03, migration 0035): tiến độ lô CV (v_hr_cv_batch_progress, hr_retry_batch_cv)
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S6-T03 v_hr_cv_batch_progress: HR A thấy tiến độ lô của mình',
  total_files::text || '|' || queued_count::text || '|' || parse_status, '1|1|queued'
  from api.v_hr_cv_batch_progress
 where batch_id = current_setting('test.hr_batch')::uuid;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
insert into results select 'S6-T03 v_hr_cv_batch_progress: HR B không thấy lô của A',
  count(*)::text, '0'
  from api.v_hr_cv_batch_progress
 where batch_id = current_setting('test.hr_batch')::uuid;
do $$
declare v_state text;
begin
  perform api.hr_retry_batch_cv('c1000000-0000-0000-0000-000000000001'::uuid);
  insert into results values ('S6-T03 hr_retry_batch_cv: HR B không retry được CV của A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T03 hr_retry_batch_cv: HR B không retry được CV của A', v_state, 'P0002');
end $$;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'S6-T03 v_hr_cv_batch_progress: seeker nhận 0 dòng',
  count(*)::text, '0'
  from api.v_hr_cv_batch_progress;
reset role;

set role anon;
set request.jwt.claims = '{}';
do $$ begin
  perform 1 from api.v_hr_cv_batch_progress;
  insert into results values ('S6-T03 v_hr_cv_batch_progress: anon bị chặn', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S6-T03 v_hr_cv_batch_progress: anon bị chặn', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Chuyển CV sang failed (giả lập worker) → HR A retry thành công về queued
update app.cvs set parse_status = 'failed', parse_error = 'corrupt_file'
 where id = 'c1000000-0000-0000-0000-000000000001'::uuid;
select app.refresh_cv_batch_status(current_setting('test.hr_batch')::uuid);
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S6-T03 hr_retry_batch_cv: HR A retry CV lỗi về queued',
  api.hr_retry_batch_cv('c1000000-0000-0000-0000-000000000001'::uuid) ->> 'parse_status', 'queued';
reset role;

-- Test nhóm 16 (S6-T04, migration 0036): xếp hạng ứng viên hr_rank, lọc CV failed & cô lập theo công ty
update app.cvs set parse_status = 'parsed', years_exp = 3.5, target_title = 'Backend Python'
 where id = 'c1000000-0000-0000-0000-000000000001'::uuid;
insert into app.cvs (id, org_id, job_id, batch_id, uploaded_by, candidate_label, storage_path,
                     file_sha256, mime, size_bytes, parse_status, parse_error)
values ('c1000000-0000-0000-0000-000000000003'::uuid,
        '10000000-0000-0000-0000-00000000000a', 3, current_setting('test.hr_batch')::uuid,
        '00000000-0000-0000-0000-00000000000b', 'failed_cv.pdf',
        'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000003.pdf',
        decode(repeat('33', 32), 'hex'), 'application/pdf', 1000, 'failed', 'corrupt_file');

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S6-T04 hr_save_rank_results: chỉ lưu CV parsed, bỏ CV failed',
  (api.hr_save_rank_results(
    3, '{"K":0.25,"M":0.35,"E":0.30,"X":0.10}'::jsonb, 'hr-rank-v1', 42,
    jsonb_build_array(
      jsonb_build_object('cv_id', 'c1000000-0000-0000-0000-000000000001', 'score_h', 84.5, 'k', 0.8, 'm', 0.9, 'e', null, 'x', 1.0),
      jsonb_build_object('cv_id', 'c1000000-0000-0000-0000-000000000003', 'score_h', 10.0, 'k', 0.1, 'm', 0.1, 'e', null, 'x', 0.1)
    )
  ) ->> 'ranked_count'), '1';
insert into results select 'S6-T04 v_hr_ranked_candidates: HR A đọc đúng điểm K/M/E/X và review mặc định',
  count(*)::text || '|' || min(score_h::text) || '|' || min(review_status) || '|' || bool_and(e is null)::text,
  '1|84.50|new|true'
  from api.v_hr_ranked_candidates where job_id = 3;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
insert into results select 'S6-T04 v_hr_ranked_candidates: HR B không thấy kết quả của A',
  count(*)::text, '0'
  from api.v_hr_ranked_candidates where job_id = 3;
do $$
declare v_state text;
begin
  perform api.hr_save_rank_results(
    3, '{"K":0.25,"M":0.35,"E":0.30,"X":0.10}'::jsonb, 'hr-rank-v1', 10,
    jsonb_build_array(jsonb_build_object('cv_id', 'c1000000-0000-0000-0000-000000000001', 'score_h', 50))
  );
  insert into results values ('S6-T04 hr_save_rank_results: HR B không ghi kết quả cho JD A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T04 hr_save_rank_results: HR B không ghi kết quả cho JD A', v_state, 'P0002');
end $$;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'S6-T04 v_hr_ranked_candidates: seeker nhận 0 dòng',
  count(*)::text, '0'
  from api.v_hr_ranked_candidates;
reset role;

set role anon;
set request.jwt.claims = '{}';
do $$ begin
  perform 1 from api.v_hr_ranked_candidates;
  insert into results values ('S6-T04 v_hr_ranked_candidates: anon bị chặn', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S6-T04 v_hr_ranked_candidates: anon bị chặn', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Test nhóm 16b (S6-D01, migration 0041): lưu corpus_size = số tin trong kho, đầu vào đủ hồ sơ CV
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S6-D01 hr_save_rank_results: lưu corpus_size của kho tin',
  (api.hr_save_rank_results(
    3, '{"K":0.25,"M":0.35,"E":0.30,"X":0.10}'::jsonb, 'hr-rank-v2+test', 40,
    jsonb_build_array(
      jsonb_build_object('cv_id', 'c1000000-0000-0000-0000-000000000001', 'score_h', 84.5, 'k', 0.8, 'm', 0.9, 'e', null, 'x', 1.0)
    ), 1234
  ) ->> 'corpus_size'), '1234';
insert into results select 'S6-D01 v_hr_ranked_candidates: ranked_total = số CV, corpus_size = số tin',
  min(ranked_total)::text || '|' || min(corpus_size)::text || '|' || min(engine_version),
  '1|1234|hr-rank-v2+test'
  from api.v_hr_ranked_candidates where job_id = 3;
insert into results select 'S6-D01 hr_get_rank_inputs: CV có sections, kỹ năng khóa skill_id, JD có work_mode',
  (d -> 'job' ? 'work_mode')::text || '|' ||
  (d -> 'candidates' -> 0 ? 'sections')::text || '|' ||
  (not (d -> 'candidates' -> 0 ? 'text_redacted'))::text,
  'true|true|true'
  from (select api.hr_get_rank_inputs(3) as d) x;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
do $$
declare v_state text;
begin
  perform api.hr_get_rank_inputs(3);
  insert into results values ('S6-D01 hr_get_rank_inputs: HR B không đọc JD/CV của A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-D01 hr_get_rank_inputs: HR B không đọc JD/CV của A', v_state, 'P0002');
end $$;
reset role;

-- Test nhóm 16c (S6-D02, migration 0042): Top N + lọc không chấm lại, input_hash, CV chưa xếp hạng
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
select api.hr_save_rank_results(
  3, '{"K":0.25,"M":0.35,"E":0.30,"X":0.10}'::jsonb, 'hr-rank-v2+test', 40,
  jsonb_build_array(
    jsonb_build_object('cv_id', 'c1000000-0000-0000-0000-000000000001', 'score_h', 84.5, 'k', 0.8, 'm', 0.9, 'e', null, 'x', 1.0,
                       'gap', jsonb_build_object('strong', jsonb_build_array(jsonb_build_object('skill_id', 'python')), 'weak', '[]'::jsonb, 'missing', '[]'::jsonb))
  ), 1234, repeat('ab', 32)
) \gset s6d02_
insert into results select 'S6-D02 hr_get_rank_inputs: last_rank có input_hash của lần chấm mới nhất',
  (api.hr_get_rank_inputs(3) -> 'last_rank' ->> 'input_hash'), repeat('ab', 32);
insert into results select 'S6-D02 hr_ranked_top: Top N = 1, đủ thông tin, không chấm lại',
  (d ->> 'ranked_total') || '|' || (d ->> 'filtered') || '|' || jsonb_array_length(d -> 'items')::text
    || '|' || (d -> 'items' -> 0 ->> 'score_h') || '|' || (d ->> 'corpus_size'),
  '1|1|1|84.50|1234'
  from (select api.hr_ranked_top(3, 1) as d) x;
insert into results select 'S6-D02 hr_ranked_top: lọc kỹ năng theo gap (quy tắc FE), năm KN, trạng thái',
  (api.hr_ranked_top(3, 10, null, array['python']) ->> 'filtered') || '|' ||
  (api.hr_ranked_top(3, 10, null, array['python', 'rust']) ->> 'filtered') || '|' ||
  (api.hr_ranked_top(3, 10, 3) ->> 'filtered') || '|' ||
  (api.hr_ranked_top(3, 10, 4) ->> 'filtered') || '|' ||
  (api.hr_ranked_top(3, 0, null, null, 'new') ->> 'filtered') || '|' ||
  (api.hr_ranked_top(3, 0, null, null, 'rejected') ->> 'filtered'),
  '1|0|1|0|1|0';
do $$
declare v_state text;
begin
  perform api.hr_ranked_top(3, 51);
  insert into results values ('S6-D02 hr_ranked_top: top_n > 50 bị từ chối', 'ok', '22023');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-D02 hr_ranked_top: top_n > 50 bị từ chối', v_state, '22023');
end $$;
reset role;

-- CV mới đọc xong sau lần chấm → unranked_parsed = 1 (view và RPC), rồi trả lại trạng thái cũ
insert into app.cvs (id, org_id, job_id, batch_id, uploaded_by, candidate_label, storage_path,
                     file_sha256, mime, size_bytes, parse_status)
values ('c1000000-0000-0000-0000-000000000004'::uuid,
        '10000000-0000-0000-0000-00000000000a', 3, current_setting('test.hr_batch')::uuid,
        '00000000-0000-0000-0000-00000000000b', 'new_cv.pdf',
        'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000004.pdf',
        decode(repeat('44', 32), 'hex'), 'application/pdf', 1000, 'parsed');
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S6-D02 hr_ranked_top: unranked_parsed đếm CV mới chưa xếp hạng',
  (api.hr_ranked_top(3) ->> 'unranked_parsed'), '1';
reset role;
delete from app.cvs where id = 'c1000000-0000-0000-0000-000000000004'::uuid;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
do $$
declare v_state text;
begin
  perform api.hr_ranked_top(3);
  insert into results values ('S6-D02 hr_ranked_top: HR B không đọc kết quả của A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-D02 hr_ranked_top: HR B không đọc kết quả của A', v_state, 'P0002');
end $$;
reset role;
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
do $$
declare v_state text;
begin
  perform api.hr_ranked_top(3);
  insert into results values ('S6-D02 hr_ranked_top: seeker bị chặn', 'ok', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-D02 hr_ranked_top: seeker bị chặn', v_state, '42501');
end $$;
reset role;
set role anon;
set request.jwt.claims = '{}';
do $$ begin
  perform api.hr_ranked_top(3);
  insert into results values ('S6-D02 hr_ranked_top: anon bị chặn', 'gọi được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S6-D02 hr_ranked_top: anon bị chặn', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Test nhóm 17 (S6-T05, migration 0037): chi tiết ứng viên & đối chiếu file gốc, cô lập theo công ty
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S6-T05 hr_get_candidate_detail: HR A đọc chi tiết ứng viên + file_available',
  (d -> 'candidate' ->> 'file_available') || '|' || (d -> 'ranking' ->> 'score_h') || '|' || (d -> 'review' ->> 'status'),
  'true|84.50|new'
  from (select api.hr_get_candidate_detail(3, 'c1000000-0000-0000-0000-000000000001'::uuid) d) t;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
do $$
declare v_state text;
begin
  perform api.hr_get_candidate_detail(3, 'c1000000-0000-0000-0000-000000000001'::uuid);
  insert into results values ('S6-T05 hr_get_candidate_detail: HR B bị chặn khi mở CV của A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T05 hr_get_candidate_detail: HR B bị chặn khi mở CV của A', v_state, 'P0002');
end $$;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
do $$
declare v_state text;
begin
  perform api.hr_get_candidate_detail(3, 'c1000000-0000-0000-0000-000000000001'::uuid);
  insert into results values ('S6-T05 hr_get_candidate_detail: seeker bị chặn', 'ok', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T05 hr_get_candidate_detail: seeker bị chặn', v_state, '42501');
end $$;
reset role;

set role anon;
set request.jwt.claims = '{}';
do $$ begin
  perform api.hr_get_candidate_detail(3, 'c1000000-0000-0000-0000-000000000001'::uuid);
  insert into results values ('S6-T05 hr_get_candidate_detail: anon bị chặn', 'ok', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S6-T05 hr_get_candidate_detail: anon bị chặn', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Test nhóm 18 (S6-T06, migration 0038): đánh giá Mới/Shortlist/Loại và ghi chú, cô lập theo JD/công ty
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
select api.hr_review_candidate(3, 'c1000000-0000-0000-0000-000000000001'::uuid, 'shortlist', '  Phù hợp kỹ năng Python  ');
insert into results select 'S6-T06 hr_review_candidate: HR A đặt shortlist + trim note',
  review_status || '|' || coalesce(review_note, ''), 'shortlist|Phù hợp kỹ năng Python'
  from api.v_hr_ranked_candidates
 where job_id = 3 and cv_id = 'c1000000-0000-0000-0000-000000000001'::uuid;
do $$
declare v_state text;
begin
  begin
    perform api.hr_review_candidate(3, 'c1000000-0000-0000-0000-000000000001'::uuid, 'hired', null);
    insert into results values ('S6-T06 hr_review_candidate: chặn trạng thái lạ', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S6-T06 hr_review_candidate: chặn trạng thái lạ', v_state, '22023');
  end;
  -- CV thuộc job 3 nhưng thử review trên job khác (test.hr_job) của cùng công ty A → P0002
  begin
    perform api.hr_review_candidate(current_setting('test.hr_job')::bigint,
                                    'c1000000-0000-0000-0000-000000000001'::uuid, 'rejected', null);
    insert into results values ('S6-T06 hr_review_candidate: chặn review CV không thuộc JD hiện tại', 'ok', 'P0002');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S6-T06 hr_review_candidate: chặn review CV không thuộc JD hiện tại', v_state, 'P0002');
  end;
end $$;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
do $$
declare v_state text;
begin
  perform api.hr_review_candidate(3, 'c1000000-0000-0000-0000-000000000001'::uuid, 'rejected', 'Phá');
  insert into results values ('S6-T06 hr_review_candidate: HR B không review được CV của A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T06 hr_review_candidate: HR B không review được CV của A', v_state, 'P0002');
end $$;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
do $$
declare v_state text;
begin
  perform api.hr_review_candidate(3, 'c1000000-0000-0000-0000-000000000001'::uuid, 'shortlist', null);
  insert into results values ('S6-T06 hr_review_candidate: seeker bị chặn', 'ok', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T06 hr_review_candidate: seeker bị chặn', v_state, '42501');
end $$;
reset role;

-- Test nhóm 19 (S6-T08, migration 0039): retention cleanup an toàn & api.hr_set_cv_keep
-- Tạo 2 CV hết hạn của công ty A: 1 giữ lại (keep = true), 1 không giữ (keep = false)
insert into app.cvs (id, org_id, job_id, uploaded_by, storage_path, file_sha256, mime, size_bytes,
                     parse_status, keep, delete_after)
values
  ('c1000000-0000-0000-0000-000000000091'::uuid,
   '10000000-0000-0000-0000-00000000000a'::uuid, 3,
   '00000000-0000-0000-0000-00000000000b'::uuid,
   'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000091.pdf',
   decode(repeat('91', 32), 'hex'), 'application/pdf', 1000, 'parsed', false, current_date - 2),
  ('c1000000-0000-0000-0000-000000000092'::uuid,
   '10000000-0000-0000-0000-00000000000a'::uuid, 3,
   '00000000-0000-0000-0000-00000000000b'::uuid,
   'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000092.pdf',
   decode(repeat('92', 32), 'hex'), 'application/pdf', 1000, 'parsed', false, current_date - 2);

-- HR A bật keep = true cho CV 91
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S6-T08 hr_set_cv_keep: HR A bật keep=true cho CV công ty A',
  (api.hr_set_cv_keep('c1000000-0000-0000-0000-000000000091'::uuid, true) ->> 'keep'), 'true';
-- authenticated không được gọi hàm worker nội bộ
do $$
declare v_state text;
begin
  perform app.enqueue_expired_cvs();
  insert into results values ('S6-T08 enqueue_expired_cvs: authenticated bị chặn', 'ok', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T08 enqueue_expired_cvs: authenticated bị chặn', v_state, '42501');
end $$;
reset role;

-- HR B không đổi được keep trên CV của công ty A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
do $$
declare v_state text;
begin
  perform api.hr_set_cv_keep('c1000000-0000-0000-0000-000000000091'::uuid, false);
  insert into results values ('S6-T08 hr_set_cv_keep: HR B không sửa được keep của A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T08 hr_set_cv_keep: HR B không sửa được keep của A', v_state, 'P0002');
end $$;
reset role;

-- Seeker không gọi được hr_set_cv_keep
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
do $$
declare v_state text;
begin
  perform api.hr_set_cv_keep('c1000000-0000-0000-0000-000000000091'::uuid, false);
  insert into results values ('S6-T08 hr_set_cv_keep: seeker bị chặn', 'ok', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S6-T08 hr_set_cv_keep: seeker bị chặn', v_state, '42501');
end $$;
reset role;

-- Truy vấn cleanup loại bỏ CV keep = true (91) và chỉ chọn CV keep = false hết hạn (92)
insert into results select 'S6-T08 list_expired_cvs_for_cleanup: loại keep=true, chọn keep=false hết hạn',
  (exists (select 1 from app.list_expired_cvs_for_cleanup(200) where cv_id = 'c1000000-0000-0000-0000-000000000091'::uuid))::text
  || '|' ||
  (exists (select 1 from app.list_expired_cvs_for_cleanup(200) where cv_id = 'c1000000-0000-0000-0000-000000000092'::uuid))::text,
  'false|true';

-- complete_cv_retention_delete: từ chối xóa keep=true, xóa keep=false hết hạn, chạy lần 2 idempotent
insert into results select 'S6-T08 complete_cv_retention_delete: giữ keep=true, xóa keep=false, idempotent',
  app.complete_cv_retention_delete(
    'c1000000-0000-0000-0000-000000000091'::uuid,
    'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000091.pdf'
  )::text || '|' ||
  app.complete_cv_retention_delete(
    'c1000000-0000-0000-0000-000000000092'::uuid,
    'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000092.pdf'
  )::text || '|' ||
  app.complete_cv_retention_delete(
    'c1000000-0000-0000-0000-000000000092'::uuid,
    'o/10000000-0000-0000-0000-00000000000a/3/c1000000-0000-0000-0000-000000000092.pdf'
  )::text,
  'false|true|false';

-- Test nhóm 20 (S6-T08, migration 0040): retention chỉ áp dụng cho CV ứng viên do HR tải.
-- CV người tìm việc tự tải đã quá delete_after vẫn không bị chọn hay xóa.
insert into app.cvs (id, owner_user_id, uploaded_by, storage_path, file_sha256, mime, size_bytes,
                     parse_status, keep, delete_after, consent_version, consent_at)
values
  ('c1000000-0000-0000-0000-000000000093'::uuid,
   '00000000-0000-0000-0000-00000000000a'::uuid,
   '00000000-0000-0000-0000-00000000000a'::uuid,
   'u/00000000-0000-0000-0000-00000000000a/c1000000-0000-0000-0000-000000000093.pdf',
   decode(repeat('93', 32), 'hex'), 'application/pdf', 1000, 'parsed', false, current_date - 5,
   'cv-2026-11', now());

insert into results select 'S6-T08 0040 list_expired_cvs_for_cleanup: bỏ qua CV người tìm việc',
  (exists (select 1 from app.list_expired_cvs_for_cleanup(1000) where cv_id = 'c1000000-0000-0000-0000-000000000093'::uuid))::text,
  'false';

insert into results select 'S6-T08 0040 complete_cv_retention_delete: không xóa CV người tìm việc',
  app.complete_cv_retention_delete(
    'c1000000-0000-0000-0000-000000000093'::uuid,
    'u/00000000-0000-0000-0000-00000000000a/c1000000-0000-0000-0000-000000000093.pdf'
  )::text || '|' ||
  (exists (select 1 from app.cvs where id = 'c1000000-0000-0000-0000-000000000093'::uuid))::text,
  'false|true';

delete from app.cvs where id = 'c1000000-0000-0000-0000-000000000093'::uuid;

-- Test nhóm 17 (S7-D02, migration 0043): giải thích AI — đầu vào theo quyền, cache, "Giải thích này sai"
insert into app.cvs (id, owner_user_id, uploaded_by, storage_path, file_sha256, mime, size_bytes,
                     parse_status, keep, delete_after, consent_version, consent_at, years_exp)
values ('c1000000-0000-0000-0000-000000000095'::uuid,
        '00000000-0000-0000-0000-00000000000a'::uuid, '00000000-0000-0000-0000-00000000000a'::uuid,
        'u/00000000-0000-0000-0000-00000000000a/c1000000-0000-0000-0000-000000000095.pdf',
        decode(repeat('95', 32), 'hex'), 'application/pdf', 1000, 'parsed', false,
        current_date + 30, 'cv-2026-11', now(), 3.5);
insert into app.match_requests (kind, requester_id, cv_id, job_id, weights, engine_version)
values ('seeker_single', '00000000-0000-0000-0000-00000000000a',
        'c1000000-0000-0000-0000-000000000095', 1, '{}', 'ranker-test')
returning id as s7_req \gset
insert into app.match_results (request_id, rank, job_id, score_h, gap)
values (:s7_req, 1, 1, 70, '{"items": [{"skill_id": "python", "level": "required", "group": "strong"}]}');
select id as s7_hr_req from app.match_requests where kind = 'hr_rank' and job_id = 3
 order by id desc limit 1 \gset
select set_config('test.s7_req', :'s7_req', false), set_config('test.s7_hr_req', :'s7_hr_req', false) \gset s7cfg_

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'S7-D02 get_explain_input: chủ lượt chấm đọc được đầu vào',
  (d ->> 'kind') || '|' || (d ->> 'audience') || '|' || (d ->> 'score') || '|' || left(d ->> 'cv_hash', 4)
    || '|' || length(d ->> 'jd_hash')::text || '|' || (d ->> 'cv_years') || '|' || (d -> 'gap' -> 'items' -> 0 ->> 'skill_id'),
  'seeker_single|seeker|70.00|9595|64|3.5|python'
  from (select api.get_explain_input(:s7_req, 1::smallint) as d) x;
insert into results select 'S7-D02 report_explanation: lần đầu saved, bấm lại updated (1 dòng)',
  (api.report_explanation(:s7_req, 1::smallint, 'câu sai', '{"source":"llm","x":"bỏ"}', '  sai kỹ năng  ') ->> 'status')
  || '|' || (api.report_explanation(:s7_req, 1::smallint, 'câu sai 2', '{"model":"m"}', null) ->> 'status'),
  'saved|updated';
do $$
declare v_state text;
begin
  perform api.get_explain_input(current_setting('test.s7_req')::bigint, 9::smallint);
  insert into results values ('S7-D02 get_explain_input: rank không có → P0002', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-D02 get_explain_input: rank không có → P0002', v_state, 'P0002');
end $$;
reset role;
insert into results select 'S7-D02 report_explanation: lưu câu, cắt comment, chỉ giữ khóa meta hợp lệ',
  string_agg(explanation || '|' || coalesce(comment, '∅') || '|' || meta::text, ';'),
  'câu sai 2|∅|{"model": "m"}'
  from app.feedback where request_id = :s7_req and kind = 'explanation_wrong';

-- Người khác: HR A không đọc lượt chấm của seeker; HR B không đọc lượt hr_rank của A
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S7-D02 get_explain_input: HR A đọc lượt hr_rank của công ty → audience hr',
  (api.get_explain_input(:s7_hr_req, 1::smallint) ->> 'audience'), 'hr';
do $$
declare v_state text;
begin
  perform api.get_explain_input(current_setting('test.s7_req')::bigint, 1::smallint);
  insert into results values ('S7-D02 get_explain_input: HR A không đọc lượt chấm của seeker', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-D02 get_explain_input: HR A không đọc lượt chấm của seeker', v_state, 'P0002');
end $$;
reset role;
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000c","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000b"}';
do $$
declare v_state text;
begin
  perform api.get_explain_input(current_setting('test.s7_hr_req')::bigint, 1::smallint);
  insert into results values ('S7-D02 get_explain_input: HR B không đọc lượt hr_rank của A', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-D02 get_explain_input: HR B không đọc lượt hr_rank của A', v_state, 'P0002');
end $$;
do $$
declare v_state text;
begin
  perform api.report_explanation(current_setting('test.s7_req')::bigint, 1::smallint, 'x');
  insert into results values ('S7-D02 report_explanation: người lạ không báo được', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-D02 report_explanation: người lạ không báo được', v_state, 'P0002');
end $$;
reset role;
set role anon;
set request.jwt.claims = '{}';
do $$ begin
  perform api.get_explain_input(1, 1::smallint);
  insert into results values ('S7-D02 get_explain_input: anon bị chặn', 'gọi được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S7-D02 get_explain_input: anon bị chặn', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- matcher_ro: đọc + ghi cache giải thích, ops.llm_* purpose explain; vẫn không đọc CV
set role matcher_ro;
insert into app.explanations (cv_hash, jd_hash, model, audience, table_hash, prompt_version, body, payload)
values (decode(repeat('95', 32), 'hex'), decode(repeat('01', 32), 'hex'), 'gemini-test', 'seeker',
        decode(repeat('02', 32), 'hex'), 'explain-test', 'Câu thử.', '{"fit":"Câu thử."}');
insert into results select 'S7-D02 matcher_ro đọc + ghi app.explanations', count(*)::text, '1'
  from app.explanations where cv_hash = decode(repeat('95', 32), 'hex');
insert into ops.llm_cache (content_hash, purpose, model, response_json)
values (decode(repeat('03', 32), 'hex'), 'explain', 'gemini-test', '{}');
insert into results select 'S7-D02 matcher_ro ghi ops.llm_cache purpose explain', count(*)::text, '1'
  from ops.llm_cache where purpose = 'explain' and content_hash = decode(repeat('03', 32), 'hex');
do $$ begin
  insert into ops.llm_cache (content_hash, purpose, model, response_json)
  values (decode(repeat('04', 32), 'hex'), 'cv_extract', 'gemini-test', '{}');
  insert into results values ('S7-D02 matcher_ro không ghi purpose khác', 'ghi được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S7-D02 matcher_ro không ghi purpose khác', 'bị chặn', 'bị chặn');
end $$;
do $$ begin
  perform 1 from app.cvs limit 1;
  insert into results values ('S7-D02 matcher_ro vẫn không đọc app.cvs', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S7-D02 matcher_ro vẫn không đọc app.cvs', 'bị chặn', 'bị chặn');
end $$;
do $$ begin
  perform 1 from app.feedback limit 1;
  insert into results values ('S7-D02 matcher_ro không đọc app.feedback', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S7-D02 matcher_ro không đọc app.feedback', 'bị chặn', 'bị chặn');
end $$;
reset role;

-- Xóa CV → cache giải thích của CV đó bị xóa (trigger 0008), phản hồi xóa theo lượt chấm
delete from app.cvs where id = 'c1000000-0000-0000-0000-000000000095'::uuid;
insert into results select 'S7-D02 xóa CV → xóa cache giải thích + phản hồi',
  (select count(*) from app.explanations where cv_hash = decode(repeat('95', 32), 'hex'))::text || '|'
  || (select count(*) from app.feedback where request_id = :s7_req)::text,
  '0|0';
delete from ops.llm_cache where purpose = 'explain' and model = 'gemini-test';

-- Test nhóm 21 (S7-T01, migration 0044): trang quản trị người dùng, đổi vai trò, khóa/mở & thu hồi phiên
-- Tạo sẵn user thử nghiệm + phiên auth.sessions
insert into auth.users (id, email, raw_user_meta_data, last_sign_in_at)
values ('00000000-0000-0000-0000-000000000071', 'target.s7t01@x.vn',
        '{"full_name":"Nguyễn S7 Target"}'::jsonb, now() - interval '2 hours');
insert into auth.sessions (user_id) values ('00000000-0000-0000-0000-000000000071');

-- Admin đang hoạt động đọc được api.v_admin_users (có email, last_sign_in_at) và tìm không phân biệt hoa/thường
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'S7-T01 v_admin_users: admin tìm email không phân biệt hoa thường',
  count(*)::text || '|' || bool_and(last_sign_in_at is not null)::text, '1|true'
  from api.v_admin_users where lower(email) like '%target.s7t01%';

-- Đổi seeker → HR không có tổ chức → 22023; user lạ → P0002; hạ admin cuối cùng → 22023; khóa thiếu lý do → 22023
do $$
declare v_state text;
begin
  begin
    perform api.admin_set_role('00000000-0000-0000-0000-000000000071'::uuid, 'hr', null);
    insert into results values ('S7-T01 admin_set_role: HR thiếu tổ chức bị chặn', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T01 admin_set_role: HR thiếu tổ chức bị chặn', v_state, '22023');
  end;
  begin
    perform api.admin_set_role('00000000-0000-0000-0000-000000009999'::uuid, 'seeker', null);
    insert into results values ('S7-T01 admin_set_role: user không tồn tại → P0002', 'ok', 'P0002');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T01 admin_set_role: user không tồn tại → P0002', v_state, 'P0002');
  end;
  begin
    perform api.admin_set_role('00000000-0000-0000-0000-00000000000d'::uuid, 'seeker', null);
    insert into results values ('S7-T01 admin_set_role: chặn tự hạ admin hoạt động cuối cùng', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T01 admin_set_role: chặn tự hạ admin hoạt động cuối cùng', v_state, '22023');
  end;
  begin
    perform api.admin_set_account_status('00000000-0000-0000-0000-000000000071'::uuid, 'locked', '   ');
    insert into results values ('S7-T01 admin_set_account_status: khóa thiếu lý do bị chặn', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T01 admin_set_account_status: khóa thiếu lý do bị chặn', v_state, '22023');
  end;
end $$;

-- Đổi seeker → HR có tổ chức hợp lệ: thành công, thu hồi auth.sessions, ghi audit_log trước/sau
select api.admin_set_role(
  '00000000-0000-0000-0000-000000000071'::uuid,
  'hr',
  '10000000-0000-0000-0000-00000000000a'::uuid
);
reset role;
insert into results select 'S7-T01 admin_set_role: đổi sang HR có org thu hồi phiên + ghi audit',
  (select role::text || '|' || coalesce(org_id::text, '') from app.profiles where user_id = '00000000-0000-0000-0000-000000000071')
  || '|' || (select count(*)::text from auth.sessions where user_id = '00000000-0000-0000-0000-000000000071')
  || '|' || (select detail ->> 'old_role' || '->' || (detail ->> 'new_role')
               from app.audit_log
              where action = 'role_changed' and entity_id = '00000000-0000-0000-0000-000000000071'
              order by id desc limit 1),
  'hr|10000000-0000-0000-0000-00000000000a|0|seeker->hr';

-- Tạo phiên mới rồi khóa user: phiên bị xóa (= 0), ghi audit có lý do; mở khóa không khôi phục phiên cũ
insert into auth.sessions (user_id) values ('00000000-0000-0000-0000-000000000071');
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
select api.admin_set_account_status('00000000-0000-0000-0000-000000000071'::uuid, 'locked', 'Spam hàng loạt');
select api.admin_set_account_status('00000000-0000-0000-0000-000000000071'::uuid, 'active', null);
reset role;
insert into results select 'S7-T01 admin_set_account_status: khóa xóa phiên, mở không khôi phục phiên + đủ 2 audit',
  (select status::text || '|' || coalesce(locked_reason, '∅') from app.profiles where user_id = '00000000-0000-0000-0000-000000000071')
  || '|' || (select count(*)::text from auth.sessions where user_id = '00000000-0000-0000-0000-000000000071')
  || '|' || (select count(*)::text from app.audit_log where action = 'status_changed' and entity_id = '00000000-0000-0000-0000-000000000071'),
  'active|∅|0|2';

-- Seeker & HR thấy 0 dòng ở v_admin_users và bị chặn 42501 khi gọi admin_set_account_status
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
insert into results select 'S7-T01 v_admin_users: seeker nhận 0 dòng', count(*)::text, '0' from api.v_admin_users;
reset role;

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
insert into results select 'S7-T01 v_admin_users: HR nhận 0 dòng', count(*)::text, '0' from api.v_admin_users;
do $$
declare v_state text;
begin
  perform api.admin_set_account_status('00000000-0000-0000-0000-000000000071'::uuid, 'locked', 'Thử');
  insert into results values ('S7-T01 admin_set_account_status: HR bị chặn', 'ok', '42501');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-T01 admin_set_account_status: HR bị chặn', v_state, '42501');
end $$;
reset role;

-- Admin bị khóa (dù cầm JWT cũ user_role=admin, account_status=active): thấy 0 dòng & bị chặn RPC
insert into auth.users (id, email, raw_user_meta_data)
values ('00000000-0000-0000-0000-000000000072', 'locked.admin@x.vn', '{"full_name":"Admin Khóa"}'::jsonb);
update app.profiles set role = 'admin', status = 'locked', locked_reason = 'Test khóa'
 where user_id = '00000000-0000-0000-0000-000000000072';

set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-000000000072","user_role":"admin","account_status":"active"}';
do $$
declare
  v_cnt   integer;
  v_state text;
begin
  select count(*) into v_cnt from api.v_admin_users;
  begin
    perform api.admin_set_role('00000000-0000-0000-0000-000000000071'::uuid, 'seeker', null);
    v_state := 'ok';
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
  end;
  insert into results values ('S7-T01 admin bị khóa: 0 dòng v_admin_users + chặn RPC',
                              v_cnt::text || '|' || v_state, '0|42501');
end $$;
reset role;

-- Test nhóm 22 (S7-T02, migration 0045): quản trị nguồn crawl, toggle & yêu cầu chạy ngay
-- Admin đọc v_admin_sources, bật/tắt nguồn (không ghi audit khi giá trị không đổi), tạo crawl_run queued
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'S7-T02 v_admin_sources: admin đọc được danh sách nguồn',
  (count(*) >= 2)::text, 'true' from api.v_admin_sources;

-- Toggle no-op trên nguồn 2 (đang is_enabled=true) không ghi thêm audit; toggle nguồn không tồn tại → P0002
select set_config(
  'test.s7t02_audit_before',
  (select count(*)::text from app.audit_log where action = 'source_toggled' and entity_id = '2'),
  false
);
select api.admin_toggle_source(2::smallint, true, null);
insert into results select 'S7-T02 admin_toggle_source: không đổi thì không ghi thêm audit',
  count(*)::text, current_setting('test.s7t02_audit_before')
  from app.audit_log where action = 'source_toggled' and entity_id = '2';

do $$
declare v_state text;
begin
  perform api.admin_toggle_source(999::smallint, true, null);
  insert into results values ('S7-T02 admin_toggle_source: nguồn không tồn tại → P0002', 'ok', 'P0002');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-T02 admin_toggle_source: nguồn không tồn tại → P0002', v_state, 'P0002');
end $$;

-- Nguồn 4 (TopCV) đang tắt → admin_request_crawl bị từ chối 22023
do $$
declare v_state text;
begin
  perform api.admin_request_crawl(4::smallint);
  insert into results values ('S7-T02 admin_request_crawl: từ chối nguồn đang tắt', 'ok', '22023');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-T02 admin_request_crawl: từ chối nguồn đang tắt', v_state, '22023');
end $$;

-- Nguồn 2 (ITviec) đang bật → tạo 1 crawl_run mới trạng thái queued + trigger manual + audit
select set_config('test.s7t02_run', (api.admin_request_crawl(2::smallint) ->> 'run_id'), false);
insert into results select 'S7-T02 admin_request_crawl: tạo crawl_run queued/manual + audit',
  r.status::text || '|' || r.trigger || '|' || (r.requested_by = '00000000-0000-0000-0000-00000000000d'::uuid)::text
  || '|' || (select exists (
               select 1 from app.audit_log
                where action = 'source_run_requested'
                  and entity_id = '2'
                  and (detail ->> 'run_id') = current_setting('test.s7t02_run')
             ))::text,
  'queued|manual|true|true'
  from ops.crawl_runs r where r.id = current_setting('test.s7t02_run')::bigint;

-- Gọi lại ngay lần 2 cho nguồn 2 → bị chặn trùng 23505 (đang queued / cooldown 10 phút)
do $$
declare v_state text;
begin
  perform api.admin_request_crawl(2::smallint);
  insert into results values ('S7-T02 admin_request_crawl: chặn bấm trùng khi đang chạy/cooldown', 'ok', '23505');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-T02 admin_request_crawl: chặn bấm trùng khi đang chạy/cooldown', v_state, '23505');
end $$;

-- Đánh dấu failed khi dispatch lỗi → chuyển status = failed, ghi error_sample
select api.admin_fail_queued_crawl(current_setting('test.s7t02_run')::bigint, 'github_502');
insert into results select 'S7-T02 admin_fail_queued_crawl: chuyển queued sang failed',
  status::text || '|' || coalesce(error_sample, ''), 'failed|github_502'
  from ops.crawl_runs where id = current_setting('test.s7t02_run')::bigint;
reset role;

-- Seeker & HR thấy 0 dòng ở v_admin_sources và bị chặn 42501 khi gọi admin_request_crawl
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
do $$
declare
  v_cnt   integer;
  v_state text;
begin
  select count(*) into v_cnt from api.v_admin_sources;
  begin
    perform api.admin_request_crawl(2::smallint);
    v_state := 'ok';
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
  end;
  insert into results values ('S7-T02 HR không đọc v_admin_sources và bị chặn admin_request_crawl',
                              v_cnt::text || '|' || v_state, '0|42501');
end $$;
reset role;

delete from ops.crawl_runs where id = current_setting('test.s7t02_run')::bigint;

-- Test nhóm 23 (S7-T03, migration 0046): hàng đợi tin nghi trùng, idempotent, conflict & merge_jobs
insert into core.jobs (title, title_norm, company_id, apply_url, description)
values
  ('Kỹ sư Backend Python Senior', 'ky su backend python senior', 1, 'https://itviec.com/s7t03-a', 'Mô tả A'),
  ('Kỹ sư Backend Python (Senior)', 'ky su backend python senior', 1, 'https://vnw.com/s7t03-b', 'Mô tả B'),
  ('Chuyên viên Data Analyst', 'chuyen vien data analyst', 1, 'https://itviec.com/s7t03-c', 'Mô tả C');

select id as s7t03_a from core.jobs where apply_url = 'https://itviec.com/s7t03-a' \gset
select id as s7t03_b from core.jobs where apply_url = 'https://vnw.com/s7t03-b' \gset
select id as s7t03_c from core.jobs where apply_url = 'https://itviec.com/s7t03-c' \gset
select set_config('test.s7t03_a', :'s7t03_a', false),
       set_config('test.s7t03_b', :'s7t03_b', false),
       set_config('test.s7t03_c', :'s7t03_c', false) \gset s7t03_cfg_

insert into core.dedup_candidates (job_a, job_b, similarity, status)
values
  (least(:s7t03_a, :s7t03_b), greatest(:s7t03_a, :s7t03_b), 0.82, 'pending'),
  (least(:s7t03_a, :s7t03_c), greatest(:s7t03_a, :s7t03_c), 0.74, 'pending');

-- HR & seeker thấy 0 dòng ở v_admin_dedup_queue; HR gọi admin_resolve_dedup bị chặn 42501
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000b","user_role":"hr","account_status":"active","org_id":"10000000-0000-0000-0000-00000000000a"}';
do $$
declare
  v_cnt   integer;
  v_state text;
begin
  select count(*) into v_cnt from api.v_admin_dedup_queue;
  begin
    perform api.admin_resolve_dedup(current_setting('test.s7t03_a')::bigint,
                                    current_setting('test.s7t03_b')::bigint, 'distinct', null);
    v_state := 'ok';
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
  end;
  insert into results values ('S7-T03 HR không đọc v_admin_dedup_queue và bị chặn RPC',
                              v_cnt::text || '|' || v_state, '0|42501');
end $$;
reset role;

-- Admin đọc v_admin_dedup_queue theo similarity giảm dần
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000d","user_role":"admin","account_status":"active"}';
insert into results select 'S7-T03 v_admin_dedup_queue: admin thấy cặp pending sắp theo similarity giảm dần',
  count(*)::text || '|' || (max(similarity) >= 0.81)::text, '2|true'
  from api.v_admin_dedup_queue where status = 'pending' and job_a = :s7t03_a;

-- Quyết định Không gộp (distinct) cho cặp (a, c) + gọi lặp lại lần 2 phải idempotent (chỉ 1 audit)
select set_config('test.s7t03_d1', api.admin_resolve_dedup(:s7t03_a, :s7t03_c, 'distinct', 'Khác vị trí') ->> 'already_resolved', false);
select set_config('test.s7t03_d2', api.admin_resolve_dedup(:s7t03_a, :s7t03_c, 'distinct', 'Gọi lại') ->> 'already_resolved', false);
insert into results select 'S7-T03 admin_resolve_dedup distinct: lần 1 lưu, lần 2 idempotent (1 audit)',
  current_setting('test.s7t03_d1')
  || '|' || current_setting('test.s7t03_d2')
  || '|' || (select count(*)::text from app.audit_log
              where action = 'dedup_resolved'
                and entity_id = least(:s7t03_a, :s7t03_c)::text || ':' || greatest(:s7t03_a, :s7t03_c)::text),
  'false|true|1';

-- Gọi quyết định ngược lại (merged) trên cặp đã distinct → báo conflict 40001
do $$
declare v_state text;
begin
  perform api.admin_resolve_dedup(current_setting('test.s7t03_a')::bigint,
                                  current_setting('test.s7t03_c')::bigint, 'merged', null);
  insert into results values ('S7-T03 admin_resolve_dedup: đổi quyết định ngược lại bị chặn 40001', 'ok', '40001');
exception when others then
  get stacked diagnostics v_state = returned_sqlstate;
  insert into results values ('S7-T03 admin_resolve_dedup: đổi quyết định ngược lại bị chặn 40001', v_state, '40001');
end $$;

-- Quyết định Gộp (merged) cho cặp (a, b): gọi core.merge_jobs đóng b (duplicate_of = a), lần 2 idempotent
select set_config('test.s7t03_m1', api.admin_resolve_dedup(:s7t03_a, :s7t03_b, 'merged', 'Trùng mô tả') ->> 'already_resolved', false);
select set_config('test.s7t03_m2', api.admin_resolve_dedup(:s7t03_a, :s7t03_b, 'merged', null) ->> 'already_resolved', false);
insert into results select 'S7-T03 admin_resolve_dedup merged: gộp bằng core.merge_jobs + idempotent',
  current_setting('test.s7t03_m1')
  || '|' || current_setting('test.s7t03_m2')
  || '|' || (select status::text || '|' || coalesce(close_reason, '') || '|' || (duplicate_of = :s7t03_a)::text
               from core.jobs where id = :s7t03_b),
  'false|true|closed|duplicate|true';

-- Cặp không tồn tại → P0002; quyết định lạ → 22023
do $$
declare v_state text;
begin
  begin
    perform api.admin_resolve_dedup(999991, 999992, 'merged', null);
    insert into results values ('S7-T03 admin_resolve_dedup: cặp không tồn tại → P0002', 'ok', 'P0002');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T03 admin_resolve_dedup: cặp không tồn tại → P0002', v_state, 'P0002');
  end;
  begin
    perform api.admin_resolve_dedup(current_setting('test.s7t03_a')::bigint,
                                    current_setting('test.s7t03_b')::bigint, 'delete', null);
    insert into results values ('S7-T03 admin_resolve_dedup: quyết định lạ → 22023', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T03 admin_resolve_dedup: quyết định lạ → 22023', v_state, '22023');
  end;
end $$;
reset role;

delete from core.jobs where id in (:s7t03_a, :s7t03_b, :s7t03_c);

-- Test nhóm 24 (S7-T04, migration 0047): rate limit dùng chung api.rate_limit_hit
-- anon: bucket auth_signup, limit 2 → lần 3 bị chặn kèm retry_after_s > 0
set role anon; set request.jwt.claims = '{}';
select set_config('test.s7t04_r1', (api.rate_limit_hit('auth_signup', '203.0.113.7', 2, 3600) ->> 'allowed'), false);
select set_config('test.s7t04_r2', (api.rate_limit_hit('auth_signup', '203.0.113.7', 2, 3600) ->> 'allowed'), false);
select set_config('test.s7t04_r3', (api.rate_limit_hit('auth_signup', '203.0.113.7', 2, 3600) ->> 'allowed'), false);
select set_config('test.s7t04_retry', (api.rate_limit_hit('auth_signup', '203.0.113.7', 2, 3600) ->> 'retry_after_s'), false);
insert into results select 'S7-T04 rate_limit_hit: anon auth_signup vượt ngưỡng bị chặn + Retry-After',
  current_setting('test.s7t04_r1') || '|' || current_setting('test.s7t04_r2') || '|' || current_setting('test.s7t04_r3')
  || '|' || (current_setting('test.s7t04_retry')::integer between 1 and 3600)::text,
  'true|true|false|true';
-- IP khác có bộ đếm riêng
insert into results select 'S7-T04 rate_limit_hit: subject khác có bộ đếm riêng',
  api.rate_limit_hit('auth_signup', '203.0.113.8', 2, 3600) ->> 'allowed', 'true';

-- anon không được dùng bucket theo người dùng; bucket lạ và limit ngoài khoảng bị từ chối
do $$
declare v_state text;
begin
  begin
    perform api.rate_limit_hit('match', 'x', 5, 60);
    insert into results values ('S7-T04 rate_limit_hit: anon không dùng được bucket user', 'ok', '42501');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T04 rate_limit_hit: anon không dùng được bucket user', v_state, '42501');
  end;
  begin
    perform api.rate_limit_hit('khong_co', 'x', 5, 60);
    insert into results values ('S7-T04 rate_limit_hit: bucket lạ → 22023', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T04 rate_limit_hit: bucket lạ → 22023', v_state, '22023');
  end;
  begin
    perform api.rate_limit_hit('auth_signin', '203.0.113.9', 0, 60);
    insert into results values ('S7-T04 rate_limit_hit: limit = 0 → 22023', 'ok', '22023');
  exception when others then
    get stacked diagnostics v_state = returned_sqlstate;
    insert into results values ('S7-T04 rate_limit_hit: limit = 0 → 22023', v_state, '22023');
  end;
end $$;
reset role;

-- Bucket theo người dùng: subject luôn là auth.uid(), p_subject giả mạo bị bỏ qua (lần 3 vẫn bị chặn)
set role authenticated;
set request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000000a","user_role":"seeker","account_status":"active"}';
select set_config('test.s7t04_u1', (api.rate_limit_hit('match', 'gia-mao-1', 2, 3600) ->> 'allowed'), false);
select set_config('test.s7t04_u2', (api.rate_limit_hit('match', 'gia-mao-2', 2, 3600) ->> 'allowed'), false);
select set_config('test.s7t04_u3', (api.rate_limit_hit('match', 'gia-mao-3', 2, 3600) ->> 'allowed'), false);
insert into results select 'S7-T04 rate_limit_hit: bucket user bỏ qua subject giả, đếm theo auth.uid',
  current_setting('test.s7t04_u1') || '|' || current_setting('test.s7t04_u2') || '|' || current_setting('test.s7t04_u3'),
  'true|true|false';

-- Người dùng đăng nhập không đọc/ghi trực tiếp bảng bộ đếm
do $$ begin
  perform 1 from ops.rate_limits limit 1;
  insert into results values ('S7-T04 ops.rate_limits: authenticated không đọc trực tiếp', 'đọc được', 'bị chặn');
exception when insufficient_privilege then
  insert into results values ('S7-T04 ops.rate_limits: authenticated không đọc trực tiếp', 'bị chặn', 'bị chặn');
end $$;
reset role;

delete from ops.rate_limits;

-- In bảng kết quả và dừng CI nếu có bất kỳ test nào FAIL
select test, got, expected, case when got = expected then 'PASS' else 'FAIL' end as status from results;

do $$
declare
  v_failed integer;
begin
  select count(*) into v_failed from results where got is distinct from expected;
  if v_failed > 0 then
    raise exception '% RLS/Auth verification test(s) FAILED!', v_failed;
  end if;
end $$;
