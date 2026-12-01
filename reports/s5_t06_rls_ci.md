# S5-T06 · Kiểm thử RLS tự động cho seeker, HR hai công ty và admin

**Sprint:** 5  
**Ngày dự kiến:** 03/12/2026 (Thứ 5)  
**User story:** US-22  
**Phụ trách:** QA  
**Estimate:** 2 điểm  
**Tiêu chí hoàn thành:** job `rls` xanh trong CI.

> **Trạng thái:** bộ test và job CI đã có trong repo, sẵn sàng chạy trên PR của S5-T06. Sau khi CI
> hoàn tất, cập nhật URL ở mục [Bằng chứng nghiệm thu](#6-bằng-chứng-nghiệm-thu); không đánh dấu hoàn
> thành nếu job `rls` chưa xanh.

## 1. Mục tiêu

Tự động kiểm tra RLS/RBAC trên một PostgreSQL 16 sạch, giả lập các thành phần Supabase cần thiết và
chứng minh rằng:

- seeker chỉ thao tác dữ liệu của chính mình và không thể tự nâng quyền;
- HR công ty A chỉ đọc/ghi dữ liệu thuộc công ty A;
- HR công ty B không thể đọc hoặc sửa dữ liệu của công ty A, kể cả khi biết ID;
- admin thực hiện được nghiệp vụ quản trị nhưng không đọc CV ứng viên theo nguyên tắc đặc quyền tối thiểu;
- bất kỳ sai lệch quyền nào cũng làm job CI thất bại.

Phạm vi kiểm thử nằm tại:

- `db/tests/supabase_ci_bootstrap.sql`: dựng role/schema tối thiểu của Supabase;
- `db/tests/rls_test.sql`: dữ liệu giả, JWT giả lập và các assertion RLS/Auth;
- `.github/workflows/ci.yml`: job `rls` chạy tự động trên pull request và khi push vào `main`.

## 2. Ma trận kiểm thử

| Actor | Được phép | Phải bị chặn | Assertion tiêu biểu trong `db/tests/rls_test.sql` |
|---|---|---|---|
| Seeker | Đọc CV, file, lịch sử match và tin đã lưu của chính mình; gửi yêu cầu HR | Đọc/sửa/xóa CV của seeker khác; xem JD riêng của HR (`core.jobs`, `api.v_hr_my_jobs`); tự đổi role; tự duyệt yêu cầu HR; gọi RPC tạo JD của HR | `seeker sees own cv`, `seekerB cannot read A cv_skills`, `S5 seeker tự đổi role thành hr`, `hr_save_job: seeker bị chặn`, `S5-T06 v_hr_my_jobs: seeker nhận 0 dòng` |
| HR công ty A | Đọc CV ứng viên và JD thuộc công ty A (`api.v_hr_my_jobs`); tạo/sửa JD cho công ty A | Xem organization/JD/kỹ năng của công ty B; tạo hoặc sửa JD với `org_id` của B | `hrA sees own candidate cv`, `S5-T06 v_hr_my_jobs: hrA chỉ thấy JD của công ty A`, `S5 hrA: không thấy JD nào của công ty B`, `S5 hrA: không tạo được JD cho công ty B` |
| HR công ty B | Đọc/ghi dữ liệu thuộc công ty B (`api.v_hr_my_jobs`, `app.organizations`) | Đọc CV, file CV trong Storage, JD, kỹ năng JD hoặc sửa/xóa JD của công ty A dù biết ID | `hrB cannot see A cv`, `S5-T06 hrB: không thấy file CV ứng viên của công ty A`, `S5-T06 hrB: không thấy kỹ năng JD của công ty A`, `S5-T06 hrB: không xóa được JD của công ty A`, `hr_get_job: HR B không đọc JD của A`, `hr_save_job: HR B không sửa JD của A` |
| Admin | Xem hồ sơ tài khoản, JD, yêu cầu HR; duyệt HR; khóa/mở tài khoản | Đọc CV ứng viên (`app.cvs`, `app.cv_skills`, `storage.objects`); duyệt lại yêu cầu đã xử lý; bỏ qua trạng thái tài khoản | `admin sees all jobs`, `admin cannot read CVs (least privilege)`, `S5-T06 admin: không đọc được file CV trong storage.objects`, `S5-T06 admin: không đọc được app.cv_skills`, `S5 v_admin_hr_requests: admin thấy yêu cầu`, `locked seeker blocked immediately from reading own CV` |

Ngoài bốn actor chính, test còn dùng `anon` làm đối chứng âm: không được đọc CV, view quản trị hoặc gọi
RPC yêu cầu đăng nhập.

## 3. Cách job CI hoạt động

Job `rls` thực hiện tuần tự:

1. Khởi tạo service `pgvector/pgvector:pg16`.
2. Chạy `db/tests/supabase_ci_bootstrap.sql` để tạo `auth`, `storage`, các role và helper cần thiết.
3. Chạy toàn bộ file trong `db/migrations/*.sql` theo thứ tự tên.
4. Chạy toàn bộ file trong `db/seed/*.sql`.
5. Chạy `db/tests/rls_test.sql` bằng `psql -v ON_ERROR_STOP=1`.
6. Ghi log bằng `tee`, đếm dòng `PASS` và yêu cầu tối thiểu 71 assertion.

Mỗi assertion ghi ba giá trị `test`, `got`, `expected`. Cuối script:

- `got = expected` được in là `PASS`;
- chỉ một assertion khác `expected` cũng phát sinh exception và làm job đỏ;
- ngưỡng số lượng `PASS` ngăn việc vô tình xóa nhiều test nhưng CI vẫn xanh.

Không dùng `service_role` cho bốn actor. Mỗi ca đặt `role authenticated` và
`request.jwt.claims` tương ứng để policy được đánh giá như request thật.

## 4. Cách chạy và đọc kết quả

CI tự chạy khi mở/cập nhật pull request. Lệnh tương đương trên Linux, khi đã có PostgreSQL 16 và các biến
`PGHOST`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`:

```bash
psql -v ON_ERROR_STOP=1 -q -f db/tests/supabase_ci_bootstrap.sql
for f in db/migrations/*.sql; do psql -v ON_ERROR_STOP=1 -q -f "$f"; done
for f in db/seed/*.sql; do psql -v ON_ERROR_STOP=1 -q -f "$f"; done
psql -v ON_ERROR_STOP=1 -f db/tests/rls_test.sql | tee rls.log
grep -c '| PASS$' rls.log
```

Kết quả hợp lệ phải đồng thời thỏa mãn:

- tiến trình `psql` trả exit code `0`;
- không có dòng `FAIL`;
- số dòng `PASS` không nhỏ hơn ngưỡng trong `.github/workflows/ci.yml`;
- GitHub Actions hiển thị job `rls` màu xanh.

## 5. Checklist nghiệm thu

- [x] Có dữ liệu giả cho seeker, HR công ty A, HR công ty B và admin.
- [x] Có ca đọc hợp lệ của từng vai trò.
- [x] Có ca truy cập chéo công ty bằng ID đã biết.
- [x] Có ca ghi/sửa trái phép, không chỉ kiểm tra `SELECT`.
- [x] Có ca chống tự nâng quyền và tự duyệt yêu cầu HR.
- [x] Có ca admin theo nguyên tắc đặc quyền tối thiểu.
- [x] Test chạy trên database sạch sau toàn bộ migration và seed.
- [x] Một assertion sai làm `db/tests/rls_test.sql` trả lỗi.
- [x] Job `rls` chạy tự động trong workflow `ci`.
- [ ] Job `rls` của PR S5-T06 xanh và URL run đã được ghi bên dưới.

## 6. Bằng chứng nghiệm thu

| Bằng chứng | Giá trị |
|---|---|
| Pull request | _Cập nhật khi mở PR_ |
| GitHub Actions run | _Cập nhật sau khi job `rls` chạy_ |
| Commit đã kiểm thử | _Cập nhật SHA_ |
| Kết quả job `rls` | _Chưa xác nhận_ |
| Số assertion PASS | _Lấy từ dòng `PASS: ...` trong log CI_ |

Task chỉ được chuyển sang **Done** sau khi dòng “Kết quả job `rls`” là **PASS** và liên kết run còn truy cập
được để reviewer đối chiếu log.

## 7. Khi test đỏ

1. Tìm dòng `FAIL` đầu tiên trong bước `rls_test.sql` và so sánh `got` với `expected`.
2. Xác định lỗi đến từ migration/policy mới hay từ fixture đã thay đổi.
3. Nếu nghiệp vụ thay đổi có chủ đích, cập nhật policy và assertion trong cùng PR; không chỉ giảm ngưỡng PASS.
4. Chạy lại trên database sạch để tránh dữ liệu từ lần chạy trước che lỗi.
5. Không đưa JWT, khóa Supabase, email thật hoặc dữ liệu CV thật vào fixture/log.
