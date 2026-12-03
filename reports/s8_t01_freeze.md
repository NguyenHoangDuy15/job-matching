# Báo cáo S8-T01 — Feature Freeze, Kiểm tra crawl 7 ngày và Ngưỡng ≥ 2.000 tin mở

> **Trạng thái:** Đã chuẩn bị đầy đủ quy tắc freeze, truy vấn đối chiếu chỉ đọc ([`db/tests/freeze_check.sql`](../db/tests/freeze_check.sql)) và quy trình dọn dữ liệu an toàn (dry-run → đóng mềm). Số liệu thực tế để `_Chờ chạy trên DB production_` để tránh ghi số giả định.

---

## 1. Thông tin Feature Freeze & Release Candidate

| Hạng mục | Giá trị |
|---|---|
| Thời điểm bắt đầu Feature Freeze | _Chờ chốt (kế hoạch: 21/12/2026, Asia/Ho_Chi_Minh)_ |
| Release Candidate SHA / Tag | _Chờ chốt sau khi merge các PR trước UAT_ |
| Người xác nhận Freeze | _Chờ cập nhật_ |
| Quy tắc merge trong giai đoạn Freeze | Chỉ nhận **hotfix lỗi blocker/high**, **dọn dữ liệu có dry-run + audit**, và **tài liệu/runbook**. Mọi tính năng mới chuyển sang backlog sau UAT / `v1.0.0`. Mọi hotfix bắt buộc có test, review, deploy staging và bằng chứng retest. |

---

## 2. Cách chạy kiểm tra (chỉ đọc)

Dán toàn bộ nội dung [`db/tests/freeze_check.sql`](../db/tests/freeze_check.sql) vào **Supabase SQL Editor** hoặc chạy bằng `psql`:

```bash
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f db/tests/freeze_check.sql
```

Truy vấn hoàn toàn **chỉ đọc (`SELECT`)**, chia thành 5 mục:
1. `1_crawl_7d_matrix`: ma trận nguồn đang bật × 7 ngày liên tiếp theo giờ Việt Nam (`Asia/Ho_Chi_Minh`).
2. `2_missing_days`: liệt kê các cặp `(source_code, ngay_thieu_run)` chưa có run `success`.
3. `3_quality_7d`: trung bình chỉ số `ops.quality_reports` trong 7 ngày (`completeness`, `validity`, `uniqueness`, `salary_parsed_pct`, `province_parsed_pct`, `schema_errors`).
4. `4_open_jobs_total` & `4b_open_jobs_by_source`: đếm số tin mở theo đúng định nghĩa production (`origin = 'crawled'`, `status = 'open'`, `duplicate_of is null`, `valid_through is null or valid_through >= today_vn`).
5. `5_data_anomalies`: đếm các nhóm dữ liệu lỗi cần rà soát trước UAT.

---

## 3. Kết quả lịch crawl 7 ngày liên tiếp

| Nguồn (`source_code`) | Số ngày có run `success` / 7 | Ngày thiếu run (`2_missing_days`) | Tổng `items_new` (7 ngày) | Tổng `http_errors` | Nguyên nhân & kết quả retry (nếu có lỗi) |
|---|---|---|---|---|---|
| `itviec` | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ cập nhật_ |
| `vietnamworks` | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ cập nhật_ |
| `topcv` | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ cập nhật_ |
| _(Các nguồn khác nếu bật)_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ cập nhật_ |

### Chất lượng dữ liệu 7 ngày (`ops.quality_reports`)

| Nguồn | Số báo cáo | `completeness` TB | `validity` TB | `uniqueness` TB | `salary_parsed_pct` TB | `province_parsed_pct` TB | Tổng `schema_errors` |
|---|---|---|---|---|---|---|---|
| _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ | _Chờ chạy_ |

---

## 4. Kết quả đếm tin mở (Ngưỡng nghiệm thu: ≥ 2.000)

Định nghĩa tin mở khóa cứng theo `api.search_jobs` và `mart.system_daily` (**không** nới lỏng để đạt số):

```sql
select count(*) as open_jobs_count
from core.jobs
where origin = 'crawled'
  and status = 'open'
  and duplicate_of is null
  and (valid_through is null or valid_through >= (now() at time zone 'Asia/Ho_Chi_Minh')::date);
```

| Chỉ số | Kết quả thực tế | Ngưỡng yêu cầu | Đạt / Chưa đạt |
|---|---|---|---|
| Tổng số tin đang mở (`4_open_jobs_total`) | _Chờ chạy_ | ≥ 2.000 | _Chờ chạy_ |

### Phương án nếu số tin mở < 2.000
- **Không** sửa định nghĩa `open` hay bỏ điều kiện `valid_through` / `duplicate_of`.
- Kiểm tra nguồn nào đang tắt hoặc bị lỗi tại `/admin/nguon`, bật thêm nguồn ổn định trong `ops.sources` (`is_enabled = true`) hoặc tăng số trang / `CRAWL_MAX_JOBS` trong cấu hình crawl, chạy bổ sung rồi đếm lại bằng cùng truy vấn trên.

---

## 5. Kiểm tra & dọn dữ liệu lỗi (Dry-run → Đóng mềm)

### 5.1. Bảng kết quả rà soát (`5_data_anomalies`)

| Loại lỗi | Số dòng trước dọn | Hành động xử lý | Số dòng đã xử lý | Số dòng sau dọn |
|---|---|---|---|---|
| `thieu_hoac_title_qua_ngan` | _Chờ chạy_ | Đóng mềm (`status = 'closed', close_reason = 'manual'`) | _Chờ chạy_ | _Chờ chạy_ |
| `thieu_cong_ty` | _Chờ chạy_ | Rà soát snapshot / đóng mềm (`close_reason = 'manual'`) nếu không khôi phục được | _Chờ chạy_ | _Chờ chạy_ |
| `apply_url_khong_hop_le` | _Chờ chạy_ | Đóng mềm (`status = 'closed', close_reason = 'manual'`) | _Chờ chạy_ | _Chờ chạy_ |
| `luong_vo_ly_am_hoac_vuot_1_ty` | _Chờ chạy_ | Đặt lại `salary_min_vnd = null, salary_max_vnd = null` (giữ `salary_raw`) | _Chờ chạy_ | _Chờ chạy_ |
| `valid_through_bat_thuong` | _Chờ chạy_ | Đặt `valid_through = null` nếu vượt > 2 năm hoặc `< posted_at` | _Chờ chạy_ | _Chờ chạy_ |
| `tin_het_han_nhung_van_open` | _Chờ chạy_ | Gọi `select * from core.close_stale_jobs();` (`status = 'expired', close_reason = 'expired'`) | _Chờ chạy_ | _Chờ chạy_ |
| `tin_vang_nhieu_lan_chua_dong` | _Chờ chạy_ | Chạy hàm đóng tin cũ (`select * from core.close_stale_jobs();`) | _Chờ chạy_ | _Chờ chạy_ |
| `hang_cho_trung_dang_cho_duyet` | _Chờ chạy_ | Xử lý qua `/admin/tin-nghi-trung` (`api.admin_resolve_dedup`) | _Chờ chạy_ | _Chờ chạy_ |

### 5.2. Nguyên tắc & mẫu SQL dọn dữ liệu an toàn
- **Luôn sao lưu trước** bằng `scripts/db_backup.sh` nếu sửa nhiều dòng.
- **Không `DELETE` cứng** khỏi `core.jobs` hay `raw.job_snapshots`; ưu tiên đóng mềm (`status = 'closed'`, `close_reason = 'manual'`, `closed_at = now()`) hoặc gọi `core.close_stale_jobs()` cho tin hết hạn (`status = 'expired'`, `close_reason = 'expired'`).
- Luôn chạy khối **dry-run** trước khi chạy `update` trong transaction:

```sql
-- Dry-run: xem trước danh sách tin mở nhưng đã quá hạn nộp
select id, public_id, title, valid_through, last_seen_at
from core.jobs
where origin = 'crawled'
  and status = 'open'
  and duplicate_of is null
  and valid_through is not null
  and valid_through < (now() at time zone 'Asia/Ho_Chi_Minh')::date
order by valid_through asc
limit 50;

-- Thực thi trong transaction (chỉ chạy sau khi xác nhận số dòng dry-run hợp lý)
begin;
select * from core.close_stale_jobs();
-- Kiểm tra kết quả (expired, closed); nếu đúng mới COMMIT, sai thì ROLLBACK.
commit;
```

---

## 6. Checklist nghiệm thu S8-T01

- [ ] Đã chạy `db/tests/freeze_check.sql` trên DB production và lưu kết quả vào các bảng ở Mục 3, 4, 5.
- [ ] Đã xác nhận đủ 7 ngày crawl cho các nguồn đang bật (hoặc ghi rõ nguyên nhân + kết quả retry).
- [ ] Đã xử lý toàn bộ lỗi dữ liệu mức high (có dry-run và số dòng trước/sau).
- [ ] Đã xác nhận số tin đang mở ≥ 2.000 theo đúng định nghĩa production.
- [ ] Đã chốt Release Candidate SHA và thời điểm Feature Freeze để bàn giao sang **S8-T02 (UAT)**.
