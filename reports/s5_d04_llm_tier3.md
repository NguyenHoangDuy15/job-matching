# S5-D04 · Phễu Tầng 3 LLM Gateway: Gemini khi Tầng 1+2 bắt < 3 kỹ năng, cache SHA-256, ghi chi phí

Ngày 01/12/2026 · Duy · Issue #524 (EN-05) · Kiểm: `scripts/check_tier3.py`, `tests/unit/test_llm_tier3.py`

> **Kết quả:** AC "JD lạ vẫn ra ≥ 3 kỹ năng hợp lệ" **đạt trên JD lạ**: 5/5 JD viết bằng cách gọi
> lạ (từ điển chỉ bắt 0–2 kỹ năng) ra 4–8 kỹ năng, gọi Gemini thật. Kiểm tay 40 kỹ năng AI thêm:
> 36 đúng, 3 sai, 1 mơ hồ (~90%). Chạy lại: 35/35 trúng cache, 0 lượt gọi. Chi phí ước tính
> 35 lượt: 0,036 USD theo giá trả phí (gói miễn phí: 0).
> **Giới hạn:** tin thật có < 3 kỹ năng phần lớn **không phải IT** (sales, thiết kế, in lụa):
> từ điển kỹ năng hướng IT nên chỉ 7/30 lên được ≥ 3 kỹ năng hợp lệ.

## 1. Cách làm và lý do

| Phần | Cách | Vì sao |
|---|---|---|
| Khi nào gọi | Tầng 1 (từ điển) + Tầng 2 (mức) ra < 3 kỹ năng bắt buộc/ưu tiên | Đa số tin đủ kỹ năng: không tốn lượt gọi, không chậm |
| Model | `gemini-3.5-flash-lite` (API), dự phòng `gemini-4-hydrogen` (chạy nền) | Backlog ghi 2.5 Flash-Lite nhưng model này đã đóng với project mới. Đo: Flash-Lite 1,2–1,5 giây, Hydrogen 23,8 giây (thinking) và hay 503 |
| JSON schema | Mảng `{skill_id, level ∈ required/preferred, evidence}`; danh sách 381 slug nằm trong prompt | Gemini **từ chối enum > ~120 giá trị** (HTTP 400 "too much branching"). Enum bị cắt còn tệ hơn: thiếu `golang` thì model chọn bừa `game_dev` |
| Hậu kiểm | Bỏ slug ngoài từ điển; bỏ kỹ năng mà câu trích không có **nguyên văn** trong JD; giữ kỹ năng Tầng 1+2 đã gắn bắt buộc/ưu tiên | Chống bịa. Đo: 1 slug lạ (`blender`), 0 câu trích bịa trên 35 JD |
| Nâng mức | Kỹ năng Tầng 1 chỉ "nhắc" ở mô tả → LLM được nâng lên bắt buộc/ưu tiên nếu có câu trích | Lần đo đầu, phần lớn kỹ năng LLM trả bị loại vì "đã có" ở mức chỉ nhắc; khớp thứ hạng nguồn (`llm` 2 > `rule_desc` 0) |
| Cache | SHA-256(`prompt_version` + văn bản JD) → `ops.llm_cache` (purpose `jd_extract`) | Cùng JD không gọi lại; đổi prompt thì đổi `prompt_version` |
| Chi phí | Mỗi lượt gọi / trúng cache ghi `ops.llm_usage` (token vào, token ra gồm thinking, `cost_usd` ước tính theo giá trả phí trong `config/llm.yaml`, `cache_hit`) | Dashboard admin (0001) cộng chi phí theo ngày |
| Lỗi | Hết giờ (API 6 giây), 429/503, thiếu khóa, hết lượt → trả kết quả Tầng 1+2, cảnh báo `llm_unavailable` | Không bao giờ làm hỏng request; AC ≤ 10 giây của `/jd/parse` giữ được |
| Quyền DB | Migration 0026: `matcher_ro` đọc/ghi `ops.llm_cache` (chỉ `jd_extract`), ghi `ops.llm_usage`; không đọc `ops.llm_usage`, vẫn không đọc `app.*` | Anh chọn cấp hẹp cho role sẵn có, không thêm secret trên Render |
| Chạy nền | Bước gắn kỹ năng sau crawl: tối đa 150 lượt gọi / lượt, cách nhau ≥ 4 giây | Gói miễn phí trả 429 khi gọi dồn (4/35 lượt lần đo đầu) |

Nối vào: `SkillLabeler` (phễu dùng chung) → `/jd/parse`, JD dán ở `/match/single-jd`, bước gắn kỹ
năng sau crawl (`post-ingest.yml` đọc secret `LLM_API_KEY`). Kỹ năng AI thêm có
`extractor = 'llm'`; `/jd/parse` trả thêm `llm.status` và cảnh báo `llm_added`.

## 2. Đo bằng Gemini thật (`check_tier3.py`)

| Tập | Ra ≥ 3 kỹ năng | Ghi chú |
|---|---|---|
| B · 5 JD tự viết, cách gọi lạ ("ngôn ngữ của Google, goroutine", "ứng dụng hình người đưa thư màu cam") | **5/5** | Từ 0–2 lên 4–8 kỹ năng: Go, PostgreSQL, Terraform, Postman, Selenium, Prometheus… |
| A · 30 tin thật Tầng 1+2 bắt < 3 kỹ năng (seed 524) | 7/30 | Phần lớn không phải IT: từ điển không có kỹ năng tương ứng |

| Chỉ số | Kết quả |
|---|---|
| Thời gian một lượt gọi | p50 ~1,2 giây; lượt bị 429 → thử lại sau 15 giây (script) |
| Lần chạy 2 | 35/35 trúng cache, 0 lượt gọi, p50 6 ms |
| Token | 91.395 vào (phần lớn là danh sách 381 kỹ năng), 3.503 ra |
| Chi phí ước tính (giá trả phí) | 0,036 USD / 35 JD ≈ 0,001 USD / JD |

**Kiểm tay 40 kỹ năng AI thêm** (Claude kiểm, cũng là bên viết code; phiếu `data/eval/tier3/check.md`,
không lên git): 36 đúng. Sai: "đàm phán, thuyết phục" → Thuyết trình; "core banking, payment" →
E-commerce; "từng làm Sale" → Đàm phán (suy diễn). Mơ hồ: "nền tảng quản lý mã của Microsoft" →
Azure DevOps (ý người viết là GitHub). Duy hoặc người khác nên xem lại phiếu.

## 3. Kiểm thử

- `tests/unit/test_llm_tier3.py` (12 test, Gemini giả): hậu kiểm (slug lạ, câu trích bịa, trùng,
  mức lạ), schema, đủ kỹ năng thì không gọi, gọi + ghi chi phí đúng giá, trúng cache không gọi lại,
  lỗi chuyển model dự phòng rồi về Tầng 1+2, giới hạn lượt gọi, hết giờ, nâng mức "chỉ nhắc",
  **AC: JD lạ qua `/jd/parse` ra ≥ 3 kỹ năng hợp lệ**, không có khóa → `off`.
- `db/tests/rls_test.sql` nhóm 10 (5 test): luồng CI local 228/228 PASS.

## 4. Việc còn lại

- Tùng: chạy `db/migrations/0026_llm_gateway.sql` trên Supabase (thiếu: API vẫn chạy, không cache,
  không ghi chi phí).
- Duy: đặt `LLM_API_KEY` trên Render và secret GitHub Actions.
- Từ điển chưa có kỹ năng ngoài IT (bán hàng, thiết kế đồ họa…): nếu cần phục vụ tin đó, mở rộng
  `config/skills.yaml`; Tầng 3 tự dùng danh sách mới.
- Tin đã gắn kỹ năng trước đây không tự chạy lại Tầng 3 (chỉ tin mới / đổi). Muốn chạy cho tin cũ
  cần chạy lại gắn kỹ năng trên production (cần duyệt).
