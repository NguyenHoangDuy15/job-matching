# Runbook xử lý sự cố và sao lưu/khôi phục DB (S7-T08)

Tài liệu này quy định cách phân loại, trực ứng cứu, xử lý sự cố sản phẩm **JobMatch** và quy trình sao lưu/khôi phục cơ sở dữ liệu bằng `scripts/db_backup.sh` và `scripts/db_restore.sh`.

> Liên kết liên quan:
> - Giám sát, Sentry, Uptime và Discord `#alerts`: [giam-sat-canh-bao.md](./giam-sat-canh-bao.md)
> - Xử lý khử trùng tin tuyển dụng: [dedup.md](./dedup.md)

---

## 1. Phân loại mức độ sự cố (SEV1–SEV3) và trực ứng cứu

Kênh điều phối chính: **Discord `#alerts`** (mọi cập nhật trạng thái sự cố đều nhắn tại đây theo thread).

| Mức độ | Tiêu chí nhận diện | Người trực chính | Thời gian xác nhận (Ack) | Leo thang (Escalation) |
|---|---|---|---|---|
| **SEV1 (Khẩn cấp)** | Web hoặc API ngưng hoạt động > 10 phút; lỗi đăng nhập/RLS toàn hệ thống; rò rỉ dữ liệu hoặc lộ secret production; hỏng/mất dữ liệu hàng loạt | Lead kỹ thuật / DevOps | ≤ 15 phút | Nhắn `@here` trên Discord `#alerts`, gọi trực tiếp thành viên liên quan; cập nhật tiến độ mỗi 15–30 phút |
| **SEV2 (Nghiêm trọng)** | Tỉ lệ lỗi API/Sentry tăng đột biến (> 5% request); tính năng cốt lõi (tìm việc, matching, ứng tuyển, batch CV) lỗi; crawl thất bại ≥ 2 ngày liên tiếp; DB gần chạm ngưỡng quota | Phụ trách module (Backend / Frontend / Data) | ≤ 60 phút | Nếu chưa có phương án giảm thiểu sau 2 giờ → chuyển Lead kỹ thuật |
| **SEV3 (Nhỏ)** | 1 nguồn crawl lẻ lỗi 1 ngày; lỗi UI không chặn luồng chính; 1 issue Sentry mới ảnh hưởng ít người dùng | Chủ sở hữu tính năng | Trong ngày làm việc | Mở GitHub Issue gắn nhãn mức độ, xử lý trong sprint |

---

## 2. Quy trình phản ứng chuẩn (5 bước)

1. **Phát hiện (Detect):** từ cảnh báo Discord `#alerts` (Uptime Monitor, Sentry, `crawl-daily.yml`), hoặc báo cáo từ người dùng/HR/admin.
2. **Xác nhận (Acknowledge):** người trực nhắn ngay vào thread `#alerts`: *"Đã nhận [SEV-x], đang kiểm tra lúc HH:MM"* để tránh chồng chéo.
3. **Giảm thiểu (Mitigate):** ưu tiên khôi phục dịch vụ trước (rollback bản deploy gần nhất, tắt tạm nguồn lỗi, xoay khóa bị lộ, chặn tải bất thường) rồi mới đào sâu nguyên nhân gốc.
4. **Khôi phục & xác minh (Recover):** kiểm tra `/healthz` (web & API), kiểm tra log Sentry không còn tăng, chạy lại luồng chính bị ảnh hưởng, thông báo *Resolved* trên `#alerts`.
5. **Hậu kiểm (Postmortem):** bắt buộc với **SEV1** và **SEV2** trong vòng 48 giờ (dùng mẫu ở Mục 6).

---

## 3. Các kịch bản sự cố thường gặp

### 3.1. Web down (Next.js / Vercel)
- **Dấu hiệu:** Uptime Monitor báo `GET https://<web-domain>/healthz` thất bại 2 chu kỳ liên tiếp.
- **Kiểm tra nhanh:**
  1. Kiểm tra trạng thái deploy gần nhất trên Vercel Dashboard và log Runtime/Edge.
  2. Kiểm tra Sentry project `jobmatch-web` xem có lỗi khởi động hoặc thiếu biến môi trường (`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `API_BASE_URL`).
  3. Kiểm tra trang trạng thái nhà cung cấp (Vercel Status, Supabase Status).
- **Xử lý:**
  - Nếu lỗi xuất hiện ngay sau một lần deploy mới → **Rollback** về deployment ổn định trước đó trên Vercel (*Promote to Production*).
  - Nếu do thiếu/sai env → sửa biến môi trường và Redeploy.
  - Xác nhận lại `GET https://<web-domain>/healthz` trả `200 {"ok": true, "service": "web", ...}`.

### 3.2. API down (FastAPI / Render hoặc Cloud Run)
- **Dấu hiệu:** Uptime Monitor báo `GET https://<api-domain>/healthz` lỗi hoặc timeout; các luồng matching / phân tích CV / giải thích AI báo lỗi 5xx.
- **Kiểm tra nhanh:**
  1. Xem log service trên Render / Cloud Run (lỗi OOM, lỗi khởi động model, lỗi kết nối `DATABASE_URL`).
  2. Xem Sentry project `jobmatch-api` cho exception mới nhất kèm `release` SHA.
  3. Thử gọi `GET https://<api-domain>/healthz` xem dịch vụ có đang cold-start hay crash loop.
- **Xử lý:**
  - Nếu lỗi sau deploy → rollback image/commit trước đó.
  - Nếu OOM / treo worker → restart service; giảm concurrency tạm thời nếu cần.
  - Nếu DB không kết nối được → chuyển sang Mục 3.4.

### 3.3. Crawl thất bại nhiều ngày liên tiếp
- **Dấu hiệu:** Discord `#alerts` nhận thông báo fail từ `.github/workflows/crawl-daily.yml` ≥ 2 ngày liên tiếp, hoặc `/admin/nguon` báo trạng thái `failed`.
- **Kiểm tra nhanh:**
  1. Mở link GitHub Actions run trong tin nhắn Discord để xem nguồn nào lỗi và mã lỗi (`403`/`429`, đổi cấu trúc HTML, lỗi DB timeout).
  2. Truy vấn lịch sử lỗi:
     ```sql
     select s.code, r.started_at, r.status, r.jobs_found, r.jobs_new, r.error_message
     from ops.crawl_runs r
     join ops.sources s on s.id = r.source_id
     order by r.started_at desc
     limit 20;
     ```
- **Xử lý:**
  - Nếu chỉ 1 nguồn bị chặn (`403`/`429`) hoặc đổi HTML → tạm tắt nguồn đó tại `/admin/nguon` (`api.admin_toggle_source`) để các nguồn khác vẫn chạy bình thường, sau đó sửa parser/header hoặc cấu hình trong `config/sources.yaml`.
  - Nếu lỗi `DATABASE_URL` hoặc secret hết hạn → cập nhật GitHub Secret và kích hoạt chạy tay (`workflow_dispatch` hoặc nút *Chạy ngay* tại `/admin/nguon`).

### 3.4. Database quá tải hoặc gần hết quota (Supabase)
- **Dấu hiệu:** API/Web trả `503`/`504`, lỗi `too many connections` hoặc cảnh báo dung lượng/egress trên Supabase Dashboard.
- **Kiểm tra nhanh:**
  1. Mở Supabase Dashboard → *Database Health / Reports* kiểm tra CPU, RAM, Disk, số kết nối đang mở.
  2. Kiểm tra truy vấn chạy lâu hoặc bị khóa:
     ```sql
     select pid, state, now() - query_start as duration, left(query, 120) as query_head
     from pg_stat_activity
     where state <> 'idle'
     order by duration desc
     limit 15;
     ```
- **Xử lý:**
  - Hủy truy vấn treo không cần thiết: `select pg_cancel_backend(<pid>);`.
  - Đảm bảo ứng dụng/API dùng **Supabase Connection Pooler** (Transaction/Session mode phù hợp), không mở kết nối trực tiếp tràn hạn mức.
  - Kiểm tra bảng log/tạm phình to (`raw.job_snapshots`, `ops.api_metrics`, `ops.rate_limits`) để lên lịch dọn dữ liệu cũ đã hết hạn (dùng SQL có dry-run trước).
  - Nếu chạm giới hạn gói miễn phí/hiện tại → thông báo Lead để nâng cấp gói hoặc giảm tần suất cron tạm thời.

### 3.5. Lộ secret / token (SEV1)
- **Dấu hiệu:** Cảnh báo gitleaks/GitHub Secret Scanning, phát hiện secret trong log/commit/ảnh chụp màn hình, hoặc truy cập bất thường.
- **Nguyên tắc:** **Xoay khóa (rotate) ngay lập tức**, không chỉ xóa dòng commit (vì lịch sử git hoặc bản sao có thể đã bị đọc).
- **Danh mục nơi cần xoay & cập nhật:**
  1. **Supabase (`DATABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `ANON_KEY`):** đổi mật khẩu DB / rotate API keys trong Supabase → *Project Settings → Database / API* → cập nhật lại ở Vercel, Render/Cloud Run, GitHub Secrets.
  2. **Cloudflare Turnstile (`TURNSTILE_SECRET_KEY`):** rotate trong Cloudflare Dashboard → cập nhật Vercel.
  3. **Sentry (`SENTRY_AUTH_TOKEN`):** thu hồi token cũ và tạo mới trong Sentry → cập nhật GitHub Secrets.
  4. **Discord (`DISCORD_WEBHOOK_URL`):** xóa webhook cũ trong kênh `#alerts`, tạo webhook mới → cập nhật GitHub Secrets, Sentry Alert, Uptime Monitor.
  5. **LLM / dịch vụ ngoài (nếu dùng):** thu hồi API key cũ tại nhà cung cấp → cập nhật biến môi trường API.
- **Xác minh sau xoay:** kiểm tra khóa cũ không còn gọi được; kiểm tra web/API/crawl hoạt động bình thường với khóa mới; kiểm tra `app.audit_log` và log truy cập xem có hành vi bất thường trong khoảng thời gian lộ khóa không.

### 3.6. Dữ liệu sai hàng loạt — Khôi phục từ backup (SEV1)
- **Dấu hiệu:** Migration hoặc script cập nhật dữ liệu chạy sai làm hỏng/mất hàng loạt bản ghi trong `core.*`, `app.*`, `ops.*`.
- **Xử lý:**
  1. Dừng ngay job/cron ghi dữ liệu (tạm tắt `crawl-daily.yml` hoặc nguồn crawl) để tránh ghi đè thêm.
  2. Chụp lại bản backup hiện trạng (trước khi sửa) bằng `scripts/db_backup.sh` vào thư mục ngoài repo để giữ bằng chứng đối chiếu.
  3. Khôi phục thử bản backup gần nhất trước thời điểm sự cố vào **DB sạch cục bộ** bằng `scripts/db_restore.sh` để xác nhận dữ liệu trong bản dump toàn vẹn và khớp số dòng.
  4. Đối chiếu dữ liệu cần phục hồi (chỉ khôi phục bảng/dòng bị ảnh hưởng hoặc khôi phục toàn bộ schema ứng dụng theo quyết định của Lead kỹ thuật).
  5. Sau khi khôi phục, chạy `db/tests/system_daily_check.sql` và kiểm tra luồng chính trên Web/API.

---

## 4. Quy trình sao lưu và khôi phục thử DB

### 4.1. Sao lưu (`scripts/db_backup.sh`)
Script chỉ dump các schema ứng dụng (`ref raw core ops mart eval app api`) bằng `pg_dump --format=custom --no-owner --no-privileges`, **không** dump các schema hệ thống Supabase (`auth`, `storage`, `realtime`, `supabase_*`, `extensions`, `graphql*`, `vault`, `pgsodium`). File dump mặc định lưu ngoài repo (`${TMPDIR:-/tmp}/jobmatch-backups`) kèm file `.sha256` và `.counts.txt`.

```bash
# Sao lưu schema ứng dụng (không in DATABASE_URL ra log)
DATABASE_URL='postgresql://<user>:<pass>@<host>:<port>/postgres' \
  BACKUP_DIR='/path/outside/repo/jobmatch-backups' \
  bash scripts/db_backup.sh
```

> **Lưu ý về `auth.users` (PII):** Nếu cần khôi phục đủ khóa ngoại từ `app.profiles` sang `auth.users`, bật `INCLUDE_AUTH_USERS=1` để dump riêng bảng `auth.users` (`--data-only -t auth.users`). File `*_auth_users.dump` chứa PII người dùng — **bắt buộc lưu ở nơi có phân quyền/mã hóa, tuyệt đối không commit vào git hay tải lên nơi công khai**.

### 4.2. Khôi phục thử vào DB sạch (`scripts/db_restore.sh`)
Script kiểm tra SHA-256, dựng container `pgvector/pgvector:pg16` tạm (nếu không truyền `RESTORE_URL`), chạy `db/tests/supabase_ci_bootstrap.sql` + cài extension (`vector`, `pg_trgm`, `unaccent`, `citext`), chạy `pg_restore --no-owner --no-privileges --exit-on-error`, đo thời gian **RTO**, so sánh số dòng với `.counts.txt` và chạy `db/tests/system_daily_check.sql`.

```bash
# Cách 1: Tự dựng container Postgres tạm (cần Docker + psql + pg_restore)
bash scripts/db_restore.sh /path/outside/repo/jobmatch-backups/jobmatch_<timestamp>.dump

# Cách 2: Khôi phục kèm auth.users vào container Postgres sạch có sẵn
RESTORE_URL='postgresql://postgres:postgres@127.0.0.1:5432/jobmatch_restore' \
  bash scripts/db_restore.sh \
    /path/outside/repo/jobmatch-backups/jobmatch_<timestamp>.dump \
    /path/outside/repo/jobmatch-backups/jobmatch_<timestamp>_auth_users.dump
```

> **Bảo vệ production:** `scripts/db_restore.sh` mặc định **chặn** nếu `RESTORE_URL` trỏ tới `*.supabase.co` hoặc `*.supabase.com` (trừ khi truyền rõ `CONFIRM_REMOTE_RESTORE=YES_I_KNOW`).

### 4.3. Kết quả diễn tập RTO / RPO

| Chỉ số | Mục tiêu đề xuất | Kết quả đo thực tế | Ghi chú |
|---|---|---|---|
| **RPO** (Độ cũ dữ liệu tối đa) | ≤ 24 giờ (backup hằng ngày) | _Chờ đo khi bật lịch backup / Supabase backup_ | Phụ thuộc tần suất chạy `db_backup.sh` hoặc gói Supabase |
| **RTO** (Thời gian khôi phục DB) | ≤ 30 phút | _Chờ chạy diễn tập thực tế (`scripts/db_restore.sh`)_ | Ghi số giây `RTO_SECONDS` và ngày chạy sau khi diễn tập |
| **Đối chiếu số dòng bảng chính** | 100% khớp nguồn (`OK`) | _Chờ chạy diễn tập thực tế_ | Bảng: `core.jobs`, `core.job_sources`, `core.dedup_candidates`, `ops.sources`, `ops.crawl_runs`, `app.profiles`, `app.applications`, `app.match_requests` |

### 4.4. Đề xuất lịch backup định kỳ (chưa tự bật)
- Nhóm cân nhắc chọn 1 trong 2 phương án trước khi kích hoạt tự động:
  1. **Supabase Managed Daily Backups / PITR** (nếu nâng gói Pro): ít công vận hành nhất, có khôi phục theo điểm thời gian.
  2. **GitHub Actions cron (03:00 giờ VN hằng ngày)** chạy `scripts/db_backup.sh`, mã hóa file dump (ví dụ `age` hoặc `gpg`), tải lên bucket private (Cloudflare R2 / GCS / S3) có lifecycle tự xóa sau 14–30 ngày.
- **Không** lưu file `.dump` trong Git repository hoặc GitHub Actions Artifact công khai.

---

## 5. Mẫu ghi nhận sự cố (Incident Log)

```markdown
### Sự cố #<số> — <Tiêu đề ngắn gọn>
- **Thời gian phát hiện:** YYYY-MM-DD HH:MM (GMT+7)
- **Thời gian khắc phục:** YYYY-MM-DD HH:MM (GMT+7)
- **Mức độ:** SEV1 / SEV2 / SEV3
- **Người phụ trách:** <Tên>
- **Phạm vi ảnh hưởng:** <Web / API / Crawl / DB — số người dùng hoặc chức năng bị ảnh hưởng>
- **Dấu hiệu & bằng chứng:** <Link Sentry issue / ảnh Uptime / link GitHub Actions run — đã che PII & secret>
- **Hành động giảm thiểu tức thời:** <Rollback / tắt nguồn / xoay khóa / ...>
- **Trạng thái:** Đang xử lý / Đã khắc phục / Đã hoàn tất Postmortem
```

---

## 6. Mẫu Postmortem (không đổ lỗi)

```markdown
# Postmortem: <Tiêu đề sự cố> (<YYYY-MM-DD>)

## 1. Tóm tắt
- **Mức độ:** SEV1 / SEV2
- **Thời gian ảnh hưởng:** <từ HH:MM đến HH:MM GMT+7, tổng thời lượng>
- **Ảnh hưởng người dùng:** <mô tả cụ thể>

## 2. Dòng thời gian (Timeline)
- `HH:MM` — Sự cố bắt đầu / cảnh báo đầu tiên xuất hiện.
- `HH:MM` — Người trực xác nhận trên `#alerts`.
- `HH:MM` — Xác định nguyên nhân / áp dụng biện pháp giảm thiểu.
- `HH:MM` — Dịch vụ hồi phục hoàn toàn và xác minh xong.

## 3. Nguyên nhân gốc (Root Cause)
- <Giải thích kỹ thuật rõ ràng, khách quan; tập trung vào hệ thống/quy trình, không đổ lỗi cá nhân.>

## 4. Điểm làm tốt & điểm cần cải thiện
- **Làm tốt:** <ví dụ: Uptime báo sau 10 phút, rollback nhanh>
- **Cần cải thiện:** <ví dụ: thiếu test hồi quy, chưa có cảnh báo sớm>

## 5. Hành động khắc phục lâu dài (Action Items)
| Việc cần làm | Người phụ trách | Hạn hoàn thành | Issue / PR |
|---|---|---|---|
| <Thêm test / sửa cảnh báo / cập nhật runbook> | <Tên> | YYYY-MM-DD | #... |
```
