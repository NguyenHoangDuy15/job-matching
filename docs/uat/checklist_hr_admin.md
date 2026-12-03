# Checklist UAT — Vai trò HR và Admin (S8-T02)

Tài liệu này dùng để điều phối và nghiệm thu buổi kiểm thử chấp nhận người dùng (UAT) cho luồng **HR** và **Admin** trên bản Release Candidate sau Feature Freeze (**S8-T01**).

> Liên kết liên quan:
> - Runbook xử lý sự cố: [docs/runbook/incident.md](../runbook/incident.md)
> - Runbook giám sát & cảnh báo: [docs/runbook/giam-sat-canh-bao.md](../runbook/giam-sat-canh-bao.md)
> - Nhật ký theo dõi & sự cố UAT: [reports/s8_t02_uat_log.md](../../reports/s8_t02_uat_log.md)

---

## 1. Thông tin phiên UAT

| Hạng mục | Giá trị |
|---|---|
| Ngày & khung giờ UAT (GMT+7) | _Chờ điền (kế hoạch: 22/12/2026)_ |
| Môi trường kiểm thử | _Staging / Production (ghi rõ URL)_ |
| Release Candidate SHA / Tag | _Chờ điền từ S8-T01_ |
| Người điều phối kỹ thuật | _Chờ điền_ |
| Người tham gia UAT (HR / Admin) | _Chờ điền_ |

---

## 2. Tài khoản & dữ liệu mẫu UAT (Người vận hành chuẩn bị)

> **Quy tắc bảo mật:** Tuyệt đối **không** dùng tài khoản cá nhân thật, email thật hoặc CV/PII thật của ứng viên. Dùng bộ CV mẫu giả trong `tests/fixtures/cv/` và dọn dữ liệu UAT sau khi kết thúc.

| Vai trò | Định danh mẫu | Mục đích kiểm thử | Đã cấp & kiểm tra đăng nhập |
|---|---|---|---|
| **Admin** | `uat-admin@example.test` | Toàn bộ luồng `/admin/*` | [ ] |
| **HR Tổ chức A** | `uat-hr-org-a@example.test` | Đăng tin, tải lô CV, xếp hạng, review, export | [ ] |
| **HR Tổ chức B** | `uat-hr-org-b@example.test` | Kiểm tra cô lập dữ liệu (không thấy dữ liệu Org A) | [ ] |
| **Seeker** | `uat-seeker@example.test` | Kiểm tra chặn truy cập `/hr/*` và `/admin/*` | [ ] |
| **Locked User** | `uat-locked@example.test` | Kiểm tra chặn đăng nhập / thu hồi phiên | [ ] |

---

## 3. Kịch bản UAT — Vai trò HR

Điền cột **Kết quả** bằng `Pass` / `Fail` / `Blocked`. Nếu `Fail`, mở GitHub Issue gắn nhãn `uat` + `severity:high|medium|low` và ghi mã issue vào cột **Ghi chú / Issue**.

| Mã | Route / Chức năng | Các bước kiểm thử | Kết quả mong đợi | Kết quả | Người xác nhận | Ghi chú / Issue |
|---|---|---|---|---|---|---|
| `HR-01` | `/hr` | Đăng nhập bằng **HR Org A**, mở trang tổng quan HR | Hiển thị tổng quan đúng tổ chức A, không báo lỗi 5xx | _Chờ chạy_ | | |
| `HR-02` | `/hr/tin-tuyen-dung/moi` | Tạo JD mới, chọn **Lưu nháp** (`is_draft = true`) | JD lưu thành công ở trạng thái nháp, hiển thị trong `/hr/tin-tuyen-dung` | _Chờ chạy_ | | |
| `HR-03` | `/hr/tin-tuyen-dung/[id]` | Mở JD vừa tạo, chỉnh sửa yêu cầu kỹ năng/mức lương và **Xuất bản** | Cập nhật thành công, trạng thái đổi sang đang mở | _Chờ chạy_ | | |
| `HR-04` | `/hr/tin-tuyen-dung/[id]/tai-cv` | Tải lên lô 3–5 CV mẫu giả (PDF/DOCX từ `tests/fixtures/cv/`) | Tải lên thành công, chuyển sang trang theo dõi lô CV | _Chờ chạy_ | | |
| `HR-05` | `/hr/tin-tuyen-dung/[id]/lo-cv/[batchId]` | Theo dõi trạng thái xử lý lô CV cho đến khi hoàn tất | Tiến độ cập nhật đúng (`queued` → `processing` → `done`), hiển thị lỗi rõ ràng nếu có file hỏng | _Chờ chạy_ | | |
| `HR-06` | `/hr/tin-tuyen-dung/[id]/ung-vien` | Xem danh sách xếp hạng ứng viên của JD; thử bộ lọc theo điểm/trạng thái | Danh sách xếp hạng có điểm khớp, bộ lọc hoạt động đúng | _Chờ chạy_ | | |
| `HR-07` | `/hr/tin-tuyen-dung/[id]/ung-vien/[cvId]` | Mở chi tiết 1 ứng viên; cập nhật trạng thái review & ghi chú | Hiển thị kỹ năng khớp/thiếu; lưu trạng thái review thành công, F5 vẫn giữ nguyên | _Chờ chạy_ | | |
| `HR-08` | `/hr/tin-tuyen-dung/[id]/ung-vien` | Bấm **Xuất danh sách** (CSV/Excel) | Tải được file hợp lệ, đủ cột, không vỡ tiếng Việt UTF-8, không chứa dữ liệu tổ chức khác | _Chờ chạy_ | | |
| `HR-09` | `/hr/ung-vien` | Xem danh sách ứng viên toàn tổ chức A | Chỉ hiển thị ứng viên thuộc các JD của Org A | _Chờ chạy_ | | |
| `HR-10` | Cô lập tổ chức (RLS) | Đăng nhập **HR Org B**, thử truy cập trực tiếp URL JD/lô CV/ứng viên của Org A | Bị chặn (403/404 hoặc không trả dữ liệu), không lộ thông tin Org A | _Chờ chạy_ | | |
| `HR-11` | Phân quyền vai trò | Đăng nhập **Seeker** và **Locked User**, thử vào `/hr` | Bị chuyển hướng/từ chối truy cập | _Chờ chạy_ | | |

---

## 4. Kịch bản UAT — Vai trò Admin

| Mã | Route / Chức năng | Các bước kiểm thử | Kết quả mong đợi | Kết quả | Người xác nhận | Ghi chú / Issue |
|---|---|---|---|---|---|---|
| `AD-01` | `/admin` | Đăng nhập **Admin**, kiểm tra dashboard tổng quan | Các thẻ số liệu (tin mở, người dùng, crawl, API metrics) tải bình thường, không lỗi | _Chờ chạy_ | | |
| `AD-02` | `/admin/yeu-cau-hr` | Xem danh sách yêu cầu đăng ký HR; thử **Duyệt** hoặc **Từ chối** 1 yêu cầu mẫu | Trạng thái cập nhật đúng, ghi nhận `app.audit_log`, tài khoản được duyệt có quyền HR | _Chờ chạy_ | | |
| `AD-03` | `/admin/nguoi-dung` | Tìm kiếm tài khoản UAT, lọc theo vai trò/trạng thái | Trả đúng danh sách, không lỗi phân trang | _Chờ chạy_ | | |
| `AD-04` | `/admin/nguoi-dung` | Thử **Khóa tài khoản** 1 user test (có lý do), kiểm tra phiên đang mở của user đó | Tài khoản chuyển `locked`, phiên hiện tại bị thu hồi, không gọi được API bảo vệ; mở khóa lại hoạt động bình thường | _Chờ chạy_ | | |
| `AD-05` | `/admin/nguon` | Xem danh sách nguồn crawl; thử **Tắt → Bật lại** 1 nguồn | Cập nhật `ops.sources.is_enabled` thành công, có audit log | _Chờ chạy_ | | |
| `AD-06` | `/admin/nguon` & `/admin/crawl-runs` | Bấm **Chạy ngay** cho 1 nguồn đang bật, kiểm tra `/admin/crawl-runs` | Tạo bản ghi `queued` (hoặc chạy thật nếu đã cấu hình trigger), hiển thị đúng trong lịch sử crawl | _Chờ chạy_ | | |
| `AD-07` | `/admin/tin-nghi-trung` | Mở 1 cặp tin nghi trùng, xem diff song song; thử **Bỏ qua** (`dismiss`) hoặc **Gộp** (`merge`) | Thao tác thành công, idempotent; nếu gộp thì tin bị gộp đóng (`close_reason = 'duplicate'`) và ẩn khỏi tìm kiếm | _Chờ chạy_ | | |
| `AD-08` | Phân quyền vai trò | Đăng nhập **HR Org A** và **Seeker**, thử vào `/admin`, `/admin/nguoi-dung`, `/admin/nguon`, `/admin/tin-nghi-trung` | Đều bị chặn hoàn toàn (redirect / 403) | _Chờ chạy_ | | |

---

## 5. Checklist theo dõi vận hành trong ngày UAT (mỗi 1–2 giờ)

Ghi kết quả từng mốc giờ vào [reports/s8_t02_uat_log.md](../../reports/s8_t02_uat_log.md):

- [ ] **Sentry (`jobmatch-web` & `jobmatch-api`):** kiểm tra issue mới xuất hiện, kiểm tra không có PII/token trong event.
- [ ] **Uptime Monitor & Discord `#alerts`:** xác nhận Web & API `UP` liên tục (`GET /healthz` = 200).
- [ ] **Supabase Database:** kiểm tra số kết nối đang mở, CPU/RAM không chạm ngưỡng.
- [ ] **Crawl runs (`ops.crawl_runs`):** không có job bị treo bất thường ở trạng thái `running`/`queued` quá lâu.
- [ ] **API metrics (`ops.api_metrics`):** kiểm tra p95 và tỉ lệ lỗi 5xx trong khung giờ UAT:
  ```sql
  select endpoint,
         count(*) as total_req,
         count(*) filter (where status >= 500) as err_5xx,
         round(percentile_cont(0.95) within group (order by latency_ms)::numeric, 1) as p95_ms
  from ops.api_metrics
  where at >= now() - interval '2 hours'
  group by endpoint
  order by total_req desc;
  ```

---

## 6. Quy tắc ghi nhận lỗi (Defect) chuyển sang S8-T03

Mỗi lỗi phát hiện trong UAT bắt buộc mở **GitHub Issue** với đầy đủ:
- **Nhãn:** `uat` + một trong các nhãn `severity:high` / `severity:medium` / `severity:low`.
- **Nội dung:** Release SHA, vai trò thực hiện, bước tái hiện, kết quả mong đợi vs thực tế, mã lỗi / Sentry issue ID (che sạch PII/token trước khi đính kèm ảnh), người phụ trách (owner).
- Mọi lỗi `severity:high` (hoặc sự cố SEV1/SEV2) phải chuyển ngay sang **S8-T03** để sửa và retest trước khi chốt phát hành.

---

## 7. Biên bản Go / No-Go (đầu vào cho S8-T03)

| Tiêu chí | Đạt / Chưa đạt | Ghi chú |
|---|---|---|
| 100% test case trong bảng HR (`HR-01..11`) và Admin (`AD-01..08`) đã có kết quả & người xác nhận | _Chờ chạy_ | |
| 0 sự cố SEV1/SEV2 chưa được xử lý trong buổi UAT | _Chờ chạy_ | |
| Mọi defect `severity:high` đã có GitHub Issue, owner và kế hoạch xử lý ở S8-T03 | _Chờ chạy_ | |
| Không có PII/CV thật trong ảnh chụp, log hoặc issue UAT | _Chờ chạy_ | |
| **Quyết định:** `GO` / `GO WITH FIXES (S8-T03)` / `NO-GO` | _Chờ chốt_ | |
