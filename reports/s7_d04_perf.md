# S7-D04 · Hiệu năng Top N với 20 người dùng đồng thời

Đo 02/12/2026 · EN-07 (#428) · Issue #579 · Script: `scripts/perf_match.py --users 20`

**Kết quả:** AC "20 người đồng thời, p95 Top N ≤ 3 giây" **đạt ở 0,5 CPU** (p95 0,9 giây) và
**không đạt ở 0,1 CPU** (p95 54 giây). Render đang chạy gói Free 0,1 CPU → cần gói ≥ 0,5 CPU
(Starter) để đạt AC trên production. Kiểm thử tải k6 trên Render thật chạy sau khi có tài khoản thử
và gói máy chủ được chốt (`tests/load/topn.js`).

## 1. Cách đo

- Endpoint thật `POST /match/jobs` (FastAPI, `api.match`), chạy trong Docker giới hạn đúng như Render:
  `--cpus 0.1 --memory 512m` (Free) và `--cpus 0.5 --memory 512m` (Starter).
- Kho tin thật qua role `matcher_ro`: 1.564 tin thật, nhân lên 1.600 (kho hiện có 1.586 tin mở).
- **20 người, mỗi người một CV riêng**: 20 CV ẩn danh của lô QA S6-D06 (`data/qa/cv_batch_50`).
  Lượt đầu của mỗi người vector hóa CV thật bằng Workers AI.
- Hành vi người dùng: vào dần trong 10 giây, gọi Top N liên tục với N 5/10/20/50 và bộ lọc tỉnh /
  hình thức làm việc thay đổi, **nghỉ 3–8 giây** giữa hai lần (đọc kết quả); chạy 120 giây.
- Supabase (PostgREST, JWT người dùng) là bản giả có độ trễ đo thật: 80 ms mỗi RPC, 60 ms mỗi lần mở
  kết nối HTTPS (Render và Supabase cùng Singapore). Kiểm tin còn mở bằng SQL thật.
- Không ghi DB production.

## 2. Kết quả

| 20 người · 120 giây | **0,5 CPU** | 0,1 CPU (gói Free hiện tại) |
|---|---|---|
| Số lượt / thông lượng | 408 lượt · 3,2 lượt/giây | 70 lượt · 0,53 lượt/giây |
| **p95 tất cả lượt (AC ≤ 3 000 ms)** | **897 ms · ĐẠT** | **53 995 ms · không đạt** |
| p50 tất cả | 270 ms | 28 848 ms |
| Lượt đầu (vector hóa CV): p50 / p95 | 1 008 / 1 435 ms | 49 051 / 56 801 ms |
| Lượt sau: p50 / p95 | 267 / 614 ms | 21 552 / 41 100 ms |
| Sau khi đủ 20 người: p95 | 374 ms | 41 100 ms |
| CPU mỗi lượt (gồm lượt đầu) | 45 ms | 177 ms |
| RAM đỉnh | 310 MB / 512 MB | 315 MB / 512 MB |
| Dựng kho tin trong RAM | 78 s | **236 s** |

Thời gian từng bước, 0,5 CPU (p50 / p95, ms): vector hóa CV 303 / 752 (chỉ lượt đầu) · đọc CV 86 / 93 ·
ghi lịch sử 87 / 95 · kiểm tin còn mở 59 / 152 · xếp hạng 13 / 178.

**Vì sao 0,1 CPU không thể đạt:** 20 người nghỉ trung bình 5,5 giây thì để p95 ≤ 3 giây máy phải xử
lý khoảng 2,4 lượt/giây, tức mỗi lượt chỉ được ≤ 42 ms CPU trên 0,1 CPU. Đo được 177 ms (CPU bị hạn
mức nên còn tốn hơn ở 0,5 CPU): phải giảm khoảng 4 lần, không phải việc tối ưu nhỏ. Máy quá tải thì
hàng đợi dài ra, mọi lượt cùng chậm (p50 29 giây).

## 3. Đã làm trong task

| # | Vấn đề (số đo) | Sửa | Tác dụng |
|---|---|---|---|
| 1 | **Kho tin dựng lại mỗi giờ dù dữ liệu không đổi**: 236 s CPU trên 0,1 CPU, giành CPU với request thật; tin chỉ đổi sau crawl hằng ngày hoặc khi HR đăng tin | `RefreshingIndex(fingerprint=…)`: mỗi giờ chỉ chạy một truy vấn "dấu vân tay" (số tin mở, `max(updated_at)`, số thẻ + `max(labeled_at)`, đoạn vector mới nhất, tuần thống kê) — 90 ms; không đổi thì bỏ qua, quá 24 giờ vẫn dựng lại cho chắc; `/health` có `refresh_skipped` | Khoảng 23/24 lượt mỗi ngày không dựng lại: bớt gần 1,5 giờ CPU-hạn-mức mỗi ngày trên 0,1 CPU |
| 2 | Không đo được kịch bản 20 người | `perf_match.py --users N --duration --ramp --think-min/max --cv-dir`: mỗi người một CV, có thời gian nghỉ, in CPU mỗi lượt | Số liệu ở mục 2 |
| 3 | Chưa có kiểm thử tải trên máy chủ thật | `tests/load/topn.js` (k6: 20 người vào dần, giữ 3 phút, ngưỡng `p(95)<3000`, in Server-Timing từng bước) + `scripts/load_tokens.py` (lấy JWT + CV cho tài khoản thử, dọn lượt chấm sau khi đo) | Chạy được ngay khi có tài khoản thử |

**Warm-up instance:** API đã nạp sẵn mô hình, kho tin, kết nối DB và phần giải thích lúc khởi động,
và `/health` tự kích hoạt dựng lại kho khi cũ. Vấn đề còn lại là **máy ngủ**: Render Free ngủ sau 15
phút không có request, mà workflow giữ ấm `cv-api-keepwarm` (lịch 10 phút) chỉ được GitHub chạy **12
lượt trong 5 ngày** (lẽ ra ~720). Ngày 02/12 gọi thử: máy thức sau 32 giây, kho tin sẵn sàng thêm 41
giây → người dùng đầu tiên sau mỗi lần ngủ chờ hơn 1 phút. Sửa: dùng pinger ngoài (mục 4). Gói
Starter không ngủ nên vấn đề này hết luôn khi nâng gói.

## 3b. Tối ưu code thêm cho 0,1 CPU (03/12/2026)

Đo CPU theo từng hàm trên mọi luồng (yappi): **`m_score` (điểm kỹ năng M) chiếm ~65% CPU mỗi lượt**,
vì mỗi lượt Top N tính M cho ~146 tin ứng viên. Nhưng từ ranker-v1.2 trọng số M = 0: M không ảnh
hưởng thứ hạng, chỉ để hiện "kỹ năng khớp / thiếu" của các tin được trả về.

**Sửa (`src/ranking/rank.py`):** khi M có trọng số 0, xếp hạng mọi ứng viên bằng K, E, X (rẻ), rồi
chỉ tính M + câu giải thích cho `keep` tin đầu; API truyền `keep = top_n + 20` (đúng số tin nó dùng,
trước đây cố định 60). Trường hợp dự phòng của `combine()` (chỉ còn thành phần trọng số 0) vẫn tính
đầy đủ. **Kết quả giống hệt cách cũ:** `tests/unit/test_rank_fast.py` so 50 ca (12 CV, có / không
vector, có bộ lọc, keep 5 / 30 / 60 / 1000, ca chỉ còn M, cấu hình M > 0) với vòng lặp cũ chép
nguyên văn: trùng tin, thứ tự, điểm, thành phần, kỹ năng khớp / thiếu, câu giải thích.

| 20 người · 0,1 CPU | Trước | Sau tối ưu |
|---|---|---|
| CPU mỗi lượt | 177 ms | **121 ms** (−32%) |
| Thông lượng | 0,53 lượt/s | 0,85 lượt/s (+60%) |
| p95 | 53 995 ms | 39 397 ms — **vẫn không đạt** |

Để đạt p95 ≤ 3 s ở 0,1 CPU cần ≤ ~42 ms CPU mỗi lượt: còn phải giảm ~3 lần nữa. Phần còn lại trải
đều (khung FastAPI, đọc / ghi qua Supabase, kiểm tin còn mở, JSON, vector hóa CV lượt đầu), không còn
một điểm nghẽn lớn để cắt. **Kết luận giữ nguyên: cần máy ≥ 0,5 CPU** (mục 4). Tối ưu này vẫn có
ích: ở mọi gói máy, mỗi lượt Top N rẻ hơn ~1/3.

## 3c. Rút thời gian máy thức dậy (03/12/2026)

**Vấn đề:** production (`ops.api_metrics`, 25/11–03/12) có **94/164 lượt chấm nhận 503** "kho tin chưa
sẵn sàng". Gói Free ngủ sau 15 phút; khi thức, API dựng lại kho tin trong RAM mất **41,6 s** (đo trên
Render 03/12), trong lúc đó mọi lượt chấm bị từ chối.

**Đo từng bước** (Docker 0,1 CPU, 1.435 tin): đọc DB ~10 s; **tách từ cho BM25 31 s**; dựng bộ so khớp
kỹ năng ~10 s; dựng chỉ mục 6 s. Tách từ chậm vì 3 chỗ chạy từng ký tự / làm lại việc thừa:

| Chỗ chậm | Sửa | Kết quả |
|---|---|---|
| `prepare()` hạ chữ thường từng ký tự bằng vòng lặp Python | `str.lower()` cả chuỗi; giữ đường cũ cho 2 ca hiếm làm đổi kết quả ("İ" hạ thành 2 ký tự, "Σ" cuối từ) | giống hệt |
| `fold()` bỏ dấu từng ký tự | `str.translate` với bảng xóa mọi dấu kết hợp | giống hệt |
| `_window()` cắt **cả văn bản phía trước** thành từ, và làm lại cho từng từ ngữ cảnh của cùng một kỹ năng | chỉ cắt đúng `window` từ sát chỗ khớp (`rsplit`/`split` có giới hạn), tính một lần mỗi lần khớp; `_norm` có cache | giống hệt |

| Đo | Trước | Sau |
|---|---:|---:|
| Tách từ 1.435 tin, CPU (máy Mac) | 1,92 s | **0,81 s** (−58%) |
| Dựng kho tin, Docker 0,1 CPU (2 lần) | 83,7 / 96,5 s | **52,7 / 50,7 s** (−40%) |
| Token sinh ra (555.240 token) | — | giống hệt từng token |
| F1 trích kỹ năng 100 JD (dev / test / gộp) | 0,849 / 0,821 / 0,832 | 0,849 / 0,821 / 0,832 |

Docker 0,1 CPU chậm hơn Render (cùng code cũ: Docker ~90 s, Render 41,6 s), nên trên Render dự kiến
còn khoảng **25 s**. Cùng bộ so khớp này dùng khi crawl gắn kỹ năng và khi đọc CV, nên hai việc đó cũng
nhanh hơn. Test: `tests/unit/test_matcher_fast_paths.py` so với bản cài đặt cũ trên 2.000 chuỗi Unicode
ngẫu nhiên và mọi vị trí khớp / mọi cỡ cửa sổ.

**Giảm tiếp (chưa làm, cần migration):** lưu sẵn token của từng tin vào DB lúc crawl
(`core.job_tokens`, kèm phiên bản bộ tách từ) để API chỉ đọc lên — bỏ được ~31 s tách từ và ~10 s dựng
bộ so khớp ở 0,1 CPU. Nếu Tùng bật UptimeRobot ping `/health` 5 phút/lần (S7-T05) thì máy gần như không
ngủ trong giờ dùng và bước này có thể không cần.

## 4. Phương án không tốn tiền (đo thêm 03/12/2026)

Cùng kịch bản 20 người, **2 CPU** và độ trễ thật từ Việt Nam tới Supabase Singapore (RPC 100 ms,
bắt tay TLS 366 ms) — mô phỏng API chạy trên một máy của nhóm: **p95 442 ms** (p50 305 ms, lượt đầu
p95 1 133 ms, 66 ms CPU / lượt, RAM 299 MB). Đạt AC với khoảng cách rộng.

| Phương án | Chi phí | CPU | Ưu | Nhược |
|---|---|---|---|---|
| **A. Máy của nhóm + Cloudflare Tunnel** (chạy image API bằng Docker, `cloudflared` mở ra Internet) | 0, không cần thẻ | ≥ 2 nhân | Đo được: p95 0,44 s; không ngủ | Máy phải bật suốt buổi demo / kiểm thử; URL cố định cần tên miền trên Cloudflare (quick tunnel `trycloudflare.com` đổi URL mỗi lần chạy → phải sửa `NEXT_PUBLIC_CV_API_URL` của web và `CORS_ORIGINS` của API) |
| **B. Azure for Students** (App Service / Container Apps) | 0: tín dụng sinh viên, không cần thẻ khi đăng ký (cần email trường) | 1 vCPU (B1) | Máy chủ thật, URL cố định, không ngủ | Tín dụng có hạn (12 tháng); cần xác minh email trường; phải dựng lại deploy (image GHCR có sẵn) |
| **C. Oracle Cloud Always Free** (ARM 4 nhân / 24 GB) | 0 lâu dài | 4 nhân | Mạnh nhất, có vùng Singapore | Cần thẻ để xác minh (không trừ tiền); hay hết máy ARM ở vùng phổ biến; tự quản trị VM |
| D. Hugging Face Spaces CPU Basic | 0 theo tài liệu (2 vCPU / 16 GB) | 2 vCPU | Code đã chuẩn bị cổng 7860 | Báo cáo cộng đồng giữa 2026: Docker Space trên CPU Basic miễn phí nay đòi PRO / lỗi quota — không chắc |
| E. Render Starter | ~7 USD/tháng | 0,5 | Không phải đổi gì | Tốn tiền |
| F. Giữ Render Free, tối ưu code | 0 | 0,1 | — | Không đạt: cần giảm CPU mỗi lượt ~4 lần |

Đề xuất: **B nếu nhóm có email trường đăng ký được Azure for Students**; nếu không, **A cho tuần demo
và buổi kiểm thử tải** (Render Free vẫn chạy làm bản dự phòng ngoài giờ demo).

## 5. Việc cần làm

1. **Chốt gói máy chủ API: Render Starter (0,5 CPU)** trong tuần demo. Đây là điều kiện để đạt AC;
   gói Free không đạt dù tối ưu code.
2. **Giữ ấm khi còn gói Free:** đăng ký UptimeRobot (miễn phí), monitor HTTP(s)
   `https://jobmatch-cv-api.onrender.com/health`, chu kỳ 5 phút, bật cảnh báo email — cũng là phần
   "giám sát uptime có cảnh báo" của EN-07 (Tùng).
3. **k6 trên Render cùng Tùng** (ghi production, cần duyệt):
   - Tùng tạo 20 tài khoản người tìm việc thử, mỗi tài khoản tải 1 CV từ `data/qa/cv_batch_50`,
     ghi `email,password` vào `data/load/accounts.csv` (gitignored).
   - `uv run python scripts/load_tokens.py tokens` → `data/load/users.json`.
   - `k6 run -e API_URL=https://jobmatch-cv-api.onrender.com -e USERS_FILE=data/load/users.json tests/load/topn.js`
   - `uv run python scripts/load_tokens.py cleanup --since "<giờ bắt đầu>" --yes` để xóa lượt chấm thử.
