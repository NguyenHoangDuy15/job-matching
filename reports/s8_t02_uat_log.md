# Nhật ký theo dõi và sự cố UAT HR/Admin (S8-T02)

> **Trạng thái:** Mẫu ghi nhận cho buổi UAT (kế hoạch: 22/12/2026). Không đưa PII, email thật hoặc CV thật vào nhật ký này.

## 1. Thông tin chung

| Hạng mục | Giá trị |
|---|---|
| Ngày thực hiện | _Chờ điền_ |
| Release Candidate SHA | _Chờ điền_ |
| Môi trường | _Staging / Production_ |
| Người trực giám sát | _Chờ điền_ |
| Checklist kịch bản | [docs/uat/checklist_hr_admin.md](../docs/uat/checklist_hr_admin.md) |

---

## 2. Nhật ký giám sát hệ thống mỗi 1–2 giờ

| Khung giờ (GMT+7) | Sentry Web (issue mới) | Sentry API (issue mới) | Uptime (`/healthz`) | `ops.crawl_runs` | `ops.api_metrics` (p95 / lỗi 5xx) | DB Connections | Ghi chú |
|---|---|---|---|---|---|---|---|
| _VD: 09:00_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | |
| _VD: 11:00_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | |
| _VD: 14:00_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | |
| _VD: 16:00_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | _Chờ ghi_ | |

---

## 3. Nhật ký sự cố & lỗi phát sinh trong UAT

| STT | Thời gian (GMT+7) | Người báo | Mã test case | Mô tả ngắn | Mức độ (`high`/`medium`/`low` hoặc `SEV1–3`) | GitHub Issue (`uat`) | Hướng xử lý / Owner | Trạng thái |
|---|---|---|---|---|---|---|---|---|
| 1 | _Chờ ghi_ | | | | | | | |

---

## 4. Tổng kết cuối buổi UAT

- Tổng số test case thực hiện: `_ / 19` (`Pass: _`, `Fail: _`, `Blocked: _`).
- Số sự cố SEV1 / SEV2 chưa xử lý: `_` (yêu cầu nghiệm thu: **0**).
- Danh sách GitHub Issue nhãn `uat` + `severity:high` chuyển sang **S8-T03**: `_Chưa có / liệt kê #issue_`.
- Bằng chứng đính kèm (đã che PII/secret):
  - [ ] Checklist [docs/uat/checklist_hr_admin.md](../docs/uat/checklist_hr_admin.md) đã điền đủ kết quả.
  - [ ] Ảnh Sentry & Uptime Monitor trong ngày UAT.
  - [ ] Đã dọn tài khoản/dữ liệu mẫu UAT sau khi kết thúc.
