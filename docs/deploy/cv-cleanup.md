# Dọn CV ứng viên quá hạn lưu trữ (S6-T08, US-24)

CV ứng viên do HR tải lên được giữ **30 ngày** (`app.cvs.delete_after`). Quá hạn thì file trong
bucket `cvs` và dòng `app.cvs` (kèm `cv_skills`, `cv_chunks`, `match_results`, `candidate_reviews`
qua FK cascade) bị xóa, **trừ** CV mà HR bật "Giữ lại" (`keep = true`).

CV người tìm việc tự tải (`owner_user_id`) **không** bị xóa tự động (giữ đúng quy ước của 0015;
migration 0040 sửa lại phạm vi 0039 đã lỡ mở rộng).

## Luồng chạy

```
GitHub Actions cv-cleanup-daily (03:17 giờ VN)
  └─ scripts/run_cv_cleanup_worker.py --enqueue
       1. app.enqueue_expired_cvs()      → đẩy CV hết hạn vào pgmq cv_delete
       2. đọc từng message, khóa dòng CV (FOR UPDATE)
       3. kiểm tenant/đường dẫn, bỏ qua CV người tìm việc, keep = true, chưa hết hạn
       4. Storage API xóa object (404 cũng coi là xong)
       5. app.complete_cv_retention_delete() xóa dòng DB + pgmq.delete, commit, nhả khóa
```

- "Hết hạn" luôn tính bằng `current_date` của Postgres (UTC), cả ở bước 3 lẫn bước 5, nên
  không có chuyện file đã xóa mà dòng DB còn.
- Khóa dòng ở bước 2 làm `api.hr_set_cv_keep` chờ tới khi xong: HR bật "Giữ lại" chen giữa
  sẽ không bị mất file.
- pg_cron `purge-expired-cvs` (10:30 giờ VN) vẫn đẩy CV vào hàng đợi; trùng thì bị bỏ qua.
- Lỗi Storage tạm thời hoặc sai khóa → message ở lại hàng đợi, workflow báo đỏ (exit 1).

## Cài đặt một lần

Repo → Settings → Secrets and variables → Actions, thêm:

| Secret | Giá trị |
|---|---|
| `DATABASE_URL` | Đã có (dùng chung `crawl-daily`), chuỗi **Session pooler** |
| `SUPABASE_URL` | `https://<ref>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase → Project Settings → API → `service_role` |

Chạy migration trên Supabase (SQL editor hoặc psql): `db/migrations/0040_cv_retention_scope.sql`
(cần 0039 đã chạy trước).

## Nghiệm thu "CV quá hạn thử nghiệm bị xóa"

1. Tải 2 CV thử (không phải CV thật) vào một JD của công ty thử, mở chi tiết ứng viên, bật
   "Giữ lại" cho CV thứ 2.
2. Đẩy hạn về quá khứ (SQL editor, chỉ với 2 CV thử):

   ```sql
   update app.cvs set delete_after = current_date - 1
    where id in ('<cv_thu_1>', '<cv_thu_2>');
   ```

3. Actions → **cv-cleanup-daily** → Run workflow với `dry_run` = true. Log phải có
   `would_delete cv_id=<cv_thu_1>` và không có `<cv_thu_2>`.
4. Chạy lại với `dry_run` = false. Log có `status=deleted` cho CV 1 và `cv_cleanup_done ... failed=0 retried=0`.
5. Kiểm tra:

   ```sql
   select id, keep from app.cvs where id in ('<cv_thu_1>', '<cv_thu_2>');  -- chỉ còn CV 2
   select action, entity_id, created_at from app.audit_log
    where action in ('cv_retention_deleted', 'cv_retention_run') order by created_at desc limit 5;
   ```

   Và Storage → bucket `cvs` → `o/<org_id>/<job_id>/`: không còn file của CV 1, file CV 2 vẫn còn.

## Chạy ở máy

```bash
DATABASE_URL=... uv run python scripts/run_cv_cleanup_worker.py --dry-run
DATABASE_URL=... SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... \
  uv run python scripts/run_cv_cleanup_worker.py --enqueue
```
