# Runbook giám sát và cảnh báo (S7-T05)

Tài liệu này hướng dẫn cấu hình, kiểm chứng và xử lý cảnh báo cho **Sentry** (Web Next.js + API FastAPI), **Uptime Monitor** (`/healthz`) và **Discord `#alerts`**.

## 1. Thành phần giám sát

| Thành phần | Endpoint / SDK | Môi trường & Release | Bảo vệ PII |
|---|---|---|---|
| Web (Next.js) | `@sentry/nextjs` (`instrumentation.ts`, `instrumentation-client.ts`) | `SENTRY_ENVIRONMENT`, `SENTRY_RELEASE` = git SHA | `sendDefaultPii: false`, không bật Session Replay, `scrubSentryEvent` xóa cookie/Authorization/email/SĐT/CV/JD |
| API (FastAPI) | `sentry-sdk` (`src/api/observability.py`) | `SENTRY_ENVIRONMENT`, `SENTRY_RELEASE` / `RENDER_GIT_COMMIT` | `send_default_pii=False`, `scrub_sentry_event` xóa header/cookie/JWT/signed URL/PII |
| Health check Web | `GET /healthz` (`apps/web/src/app/healthz/route.ts`) | Trả `200 { ok: true, service: "web", environment, release }` | Không gọi DB, `Cache-Control: no-store`, không trả secret |
| Health check API | `GET /healthz` (`src/api/main.py`) | Trả `200 { ok: true, service: "api", warm, environment, release }` | Không gọi DB/LLM, `Cache-Control: no-store`, không trả secret |
| Crawl hằng ngày | `.github/workflows/crawl-daily.yml` | Gửi cảnh báo Discord khi job `crawl` thất bại | Chỉ gửi tên nguồn, loại chạy và link GitHub Actions run |

## 2. Cấu hình một lần (người vận hành thực hiện)

### 2.1. Tạo webhook kênh `#alerts` trên Discord
1. Vào Discord server của nhóm → kênh `#alerts` → **Edit Channel → Integrations → Webhooks → New Webhook**.
2. Sao chép Webhook URL, lưu vào **GitHub Actions Secret** `DISCORD_WEBHOOK_URL` (không commit vào repo).

### 2.2. Tạo project Sentry (Web + API)
1. Tạo 2 project trên Sentry: `jobmatch-web` (Next.js) và `jobmatch-api` (FastAPI).
2. Cấu hình biến môi trường (không commit):
   - **Web:** `NEXT_PUBLIC_SENTRY_DSN`, `SENTRY_DSN`, `NEXT_PUBLIC_SENTRY_ENVIRONMENT=production`, `SENTRY_ENVIRONMENT=production`, `NEXT_PUBLIC_SENTRY_RELEASE=<git-sha>`, `SENTRY_RELEASE=<git-sha>`.
   - **Upload source map (CI production):** đặt GitHub Secrets `SENTRY_AUTH_TOKEN`, `SENTRY_ORG`, `SENTRY_PROJECT`.
   - **API (Render / Cloud Run):** `SENTRY_DSN`, `SENTRY_ENVIRONMENT=production`, `SENTRY_RELEASE=<git-sha>` (Render tự cung cấp `RENDER_GIT_COMMIT`).
3. Nối Sentry Alert Rule → Discord webhook:
   - Rule 1 (**Lỗi mới**): *When a new issue is created* → gửi Discord `#alerts` (cooldown 30 phút).
   - Rule 2 (**Tăng đột biến**): *When event count > 10 in 5 minutes* → gửi Discord `#alerts` (cooldown 15 phút).

### 2.3. Tạo Uptime Monitor (UptimeRobot hoặc Better Stack)
1. Tạo 2 monitor HTTP(S):
   - **Web:** `GET https://<web-domain>/healthz` (kỳ vọng HTTP `200`, chuỗi `"ok":true`).
   - **API:** `GET https://<api-domain>/healthz` (kỳ vọng HTTP `200`, chuỗi `"ok":true`).
2. Chu kỳ kiểm tra **5 phút**, tối thiểu **2 vùng địa lý** (nếu gói hỗ trợ).
3. Chống spam: chỉ gửi cảnh báo sau **2 lần kiểm tra lỗi liên tiếp** (≈ 10 phút), bật **thông báo recovery** khi dịch vụ lên lại.
4. Gắn Alert Contact tới Discord webhook `#alerts`.

## 3. Kiểm chứng cảnh báo thử (không cần hạ production)

1. **Lỗi thử Web:** đăng nhập tài khoản **admin đang hoạt động**, mở DevTools Console chạy:
   ```js
   await fetch("/api/admin/debug-sentry", { method: "POST" }).then((r) => r.json());
   ```
   Kiểm tra Sentry `jobmatch-web` có issue `S7-T05 controlled Web Sentry test error` kèm đúng `environment`/`release` và không có `Cookie`/`Authorization`/email; kiểm tra Discord `#alerts` nhận tin.
2. **Lỗi thử API:** gửi `POST https://<api-domain>/admin/debug-sentry` kèm `Authorization: Bearer <admin-jwt>`. Kiểm tra issue `S7-T05 controlled API Sentry test error` trên Sentry `jobmatch-api` (không chứa token/PII) và tin Discord.
3. **Uptime thử:** tạo tạm 1 monitor trỏ vào URL không tồn tại (`/healthz-test-404`) → xác nhận Discord nhận cảnh báo DOWN → đổi lại `/healthz` → xác nhận nhận tin UP/Recovery → xóa monitor thử.

## 4. Trực sự cố, xác nhận (Ack) và leo thang (Escalation)

| Mức độ | Ví dụ | Owner trực chính | Thời gian Ack | Leo thang |
|---|---|---|---|---|
| **SEV1** | Web hoặc API down > 10 phút, rò rỉ dữ liệu | Lead kỹ thuật / DevOps | ≤ 15 phút | Nhắn trực tiếp toàn nhóm trên Discord `#alerts`, kích hoạt runbook sự cố (`docs/runbook/incident.md`) |
| **SEV2** | Tỉ lệ lỗi API/Sentry tăng đột biến, crawl fail 2 ngày liên tiếp | Người phụ trách module liên quan | ≤ 60 phút | Nếu chưa xử lý sau 2 giờ → chuyển Lead kỹ thuật |
| **SEV3** | 1 lỗi mới ít ảnh hưởng, crawl fail 1 nguồn lẻ | Chủ sở hữu tính năng | Trong ngày làm việc | Ghi GitHub Issue gắn nhãn mức độ để xử lý theo sprint |
