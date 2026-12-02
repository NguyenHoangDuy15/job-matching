# Worker đọc lô CV của HR bằng GitHub Actions (S6-D06, US-24)

HR tải lô CV → mỗi CV vào hàng đợi pgmq `cv_parse` (migration 0033). Worker
(`scripts/run_cv_parse_worker.py`) đọc CV, che PII, gắn kỹ năng, cắt đoạn + vector, ghi kết quả.
Worker chạy bằng **GitHub Actions** (`.github/workflows/cv-parse-worker.yml`) như crawl và dọn CV;
nhóm không dùng GCP nên `scripts/deploy_cv_worker_job.sh` (Cloud Run) không dùng.

## Luồng

```
HR tải xong lô (web) ──► POST /hr/cv-batches/{id}/process (API Render, JWT của HR)
                              │ kiểm lô thuộc công ty HR, còn CV chờ
                              ▼
                       GitHub API: chạy workflow cv-parse-worker
                              ▼
                 runner: rút sạch hàng đợi cv_parse ──► app.cvs parsed / failed (Realtime → web)
```

- **Kích hoạt ngay** khi HR tải xong lô hoặc bấm "Thử lại" file lỗi (web gọi route API).
- **Lịch 5 phút một lần** dọn CV còn sót; hàng đợi rỗng thì thoát ngay, không nạp mô hình.
- **Bấm tay:** Actions → cv-parse-worker → Run workflow.
- Mỗi lượt rút sạch cả hàng đợi; workflow chạy một lượt tại một thời điểm, API bỏ qua lượt gọi lặp
  trong 15 giây.

## Cài đặt (một lần)

1. **Secret của repo** (GitHub → Settings → Secrets and variables → Actions → New repository secret):
   - `SUPABASE_URL`: `https://<ref>.supabase.co`
   - `SUPABASE_SERVICE_ROLE_KEY`: Supabase → Project Settings → API → `service_role`
   - Đã có sẵn: `DATABASE_URL` (Session pooler), `CF_ACCOUNT_ID`, `CF_API_TOKEN`.

   Hai secret mới này cũng là thứ workflow dọn CV (`cv-cleanup-daily`, S6-T08) đang thiếu.
2. **Token để API kích hoạt workflow:** GitHub → Settings → Developer settings → Fine-grained tokens
   → Generate new token:
   - Repository access: **Only select repositories** → `job-matching`
   - Permissions → Repository → **Actions: Read and write** (không cấp quyền nào khác)
   - Hết hạn: cuối học kỳ.
3. **Render** → service API → Environment → thêm `GITHUB_DISPATCH_TOKEN` = token bước 2 → lưu
   (Render tự deploy lại).
4. Merge PR lên `main` (workflow chỉ được kích hoạt từ nhánh mặc định).

Không gửi khóa hay token qua chat, không commit.

## Kiểm tra sau khi cài

1. Actions → cv-parse-worker → Run workflow: hàng đợi rỗng thì log có `cv_worker_skip`, xong
   trong khoảng 20 giây.
2. HR tải một lô thử (tài khoản HR thử, CV từ `scripts/make_cv_batch.py`): trang tiến độ lô chuyển
   `queued → parsing → parsed` trong vòng 1 phút; Actions có một lượt chạy với lý do `batch <id>`.
3. Không có token trên Render: route trả `"reason": "not_configured"`, CV vẫn được lượt chạy theo lịch
   xử lý (chậm nhất khoảng 5–10 phút).

## Mã trả về của route

| Trường hợp | HTTP | `reason` / `error` |
|---|---|---|
| Đã kích hoạt | 200 | `dispatched: true` |
| Không còn CV chờ | 200 | `nothing_queued` |
| Đã kích hoạt trong 15 giây trước | 200 | `recently_dispatched` |
| Render chưa có token | 200 | `not_configured` |
| Lô không thuộc công ty HR | 404 | `batch_not_found` |
| Không phải HR | 403 | `forbidden` |
| GitHub từ chối / lỗi mạng | 502 | `dispatch_failed` |
