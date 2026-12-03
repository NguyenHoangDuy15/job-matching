# Kiểm thử tải k6 — 20 người dùng đồng thời (S7-T06)

## 1. Điều kiện trước khi chạy

1. Không chạy vào production khi chưa thống nhất cửa sổ chạy với Duy và nhóm vận hành.
2. Dùng tài khoản test riêng (`K6_SEEKER_EMAIL` / `K6_SEEKER_PASSWORD`) và CV test không chứa PII thật.
3. Trước khi chạy chính thức 20 VU, tạm nới ngưỡng rate limit (S7-T04) bằng biến môi trường:
   - Web: `RATE_LIMIT_MULTIPLIER=10`
   - API: tăng tạm `MATCH_RATE_LIMIT_PER_MINUTE` (ví dụ `200`)
   - **Khôi phục về giá trị mặc định ngay sau khi kết thúc cửa sổ test.**

## 2. Cài đặt k6

- Windows (winget): `winget install GrafanaLabs.k6 --source winget`
- macOS: `brew install k6`
- Linux: xem https://grafana.com/docs/k6/latest/set-up/install-k6/

## 3. Chạy thử nhỏ (smoke 2 VU / 30 giây)

```powershell
$env:K6_SMOKE = "1"
$env:K6_WEB_URL = "https://<staging-web>"
$env:K6_API_URL = "https://<staging-api>"
k6 run tests/load/k6_main.js
```

## 4. Chạy chính thức 20 VU đồng thời (ramp 1m → giữ 5m → ramp down 30s)

Ghi lại chính xác mốc bắt đầu/kết thúc theo giờ Việt Nam (`Asia/Ho_Chi_Minh`) và mã commit (`git rev-parse --short HEAD`), rồi chạy:

```powershell
Remove-Item Env:K6_SMOKE -ErrorAction SilentlyContinue
k6 run --summary-export reports/k6_summary.json tests/load/k6_main.js
```

> Lưu ý: Không commit token/cookie/email vào `reports/k6_summary.json`.

## 5. Đối chiếu với `ops.api_metrics` và Dashboard Admin

Chạy câu SQL sau trong Supabase SQL Editor với đúng khung giờ Việt Nam vừa đo (`<START_VN>`, `<END_VN>`):

```sql
select
  route,
  count(*) as total_requests,
  count(*) filter (where status_code >= 500) as errors_5xx,
  count(*) filter (where status_code = 429) as rate_limited_429,
  round(percentile_cont(0.95) within group (order by latency_ms)::numeric, 1) as p95_ms,
  round(percentile_cont(0.99) within group (order by latency_ms)::numeric, 1) as p99_ms
from ops.api_metrics
where at >= '<START_VN>+07'::timestamptz
  and at <= '<END_VN>+07'::timestamptz
group by route
order by total_requests desc;
```

Sau khi có số liệu thật từ k6 và `ops.api_metrics`, điền vào [reports/s7_t06_k6.md](../../reports/s7_t06_k6.md).
