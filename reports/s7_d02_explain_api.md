# S7-D02 · API /explain + cache theo (cv_hash, jd_hash) + "Giải thích này sai"

Đo 02/12/2026 · prompt `explain-v5` · model `gemini-3.5-flash-lite`.

## Đã làm

| Phần | File |
|---|---|
| Migration: cache theo (cv_hash, jd_hash, model, audience, table_hash), quyền `matcher_ro`, RPC đầu vào + RPC báo sai | `db/migrations/0043_explain_cache.sql` |
| Route `POST /explain`: RAM → RPC kiểm quyền → cache DB → Gemini / câu mẫu; giới hạn lượt gọi | `src/api/explain.py` |
| Cache `app.explanations` + chi phí `ops.llm_usage` (purpose `explain`) | `src/explain/store.py` |
| 3 kiểu `gap` đã lưu → bảng bằng chứng, bỏ câu trích CV | `src/explain/evidence.py` (`items_from_stored`) |
| Bản cho nhà tuyển dụng (gọi "ứng viên", gợi ý hỏi khi phỏng vấn) | `src/explain/prompt.py` (`RULES_HR`), Guard luật `wrong_audience` |
| Tài liệu cho web | `docs/api/explain.md` |
| Đo trên API đã triển khai | `scripts/bench_explain.py` |

## Kiểm tra

- RLS local (Docker, migration 0001 → 0043 + seed): **333/333 PASS**, gồm 15 test mới nhóm 17: chủ
  kết quả đọc được đầu vào; HR cùng công ty đọc lượt `hr_rank` (audience `hr`); HR khác công ty /
  HR đọc kết quả của người tìm việc / người lạ báo sai → `P0002`; anon bị chặn; `matcher_ro` đọc +
  ghi `app.explanations`, ghi `ops.llm_cache` purpose `explain` nhưng không ghi purpose khác, vẫn
  không đọc `app.cvs` / `app.feedback`; báo sai lần 2 chỉ cập nhật 1 dòng, khóa `meta` lạ bị bỏ;
  xóa CV → xóa cache giải thích và phản hồi.
- `tests/unit/test_api_explain.py` (17 test, Supabase + Gemini giả): lần 1 LLM → lần 2 RAM (không gọi
  Supabase / Gemini) → sau khi xóa RAM: cache DB; cache RAM theo từng người; bản HR + không gửi câu
  trích CV cho Gemini; lỗi RPC → 404 / 403 / 502; kết quả cũ → 409; hết lượt → câu mẫu `busy` không
  nhớ; không khóa / không kỹ năng → câu mẫu; 3 kiểu gap; câu mẫu HR qua Guard.
- Toàn bộ `pytest` pass; `ruff check`, `ruff format --check` sạch.

## Đo lại 30 mẫu với prompt v5 (`scripts/eval_explain.py run [--audience hr]`)

| Bản | Câu LLM / câu mẫu | Kỹ năng bịa trong câu hiện | Bịa ở lượt đầu (Guard chặn) | Lần đầu p50 / p95 / max |
|---|---|---|---|---|
| Người tìm việc | 28 / 2 | **0** | 0 | 1,3 / 2,8 / 3,5 giây |
| Nhà tuyển dụng | 26 / 4 | **0** | 1 (khai sai claim) | 1,4 / 3,7 / 3,8 giây |

Câu mẫu do LLM liệt kê quá 4 kỹ năng một phần ở cả 2 lượt (bản HR hay gộp nhiều kỹ năng hơn).

## AC "lần 2 trả từ cache ≤ 200 ms" — chưa đo trên Render

Cần theo thứ tự: merge PR → chạy migration 0043 trên Supabase → Render tự deploy → chạy

```bash
API_URL=... EXPLAIN_TOKEN=<JWT tài khoản thử> uv run python scripts/bench_explain.py <request_id:rank> ...
```

Script đo cho mỗi dòng: lần 1, lần 2 (cache RAM), lần 3 bỏ qua RAM (cache DB qua RPC kiểm quyền).
Bước này ghi `app.explanations`, `ops.llm_usage` trên production nên cần duyệt.

Ước lượng: lần 2 trúng RAM không gọi mạng nào (chỉ kiểm JWT), nên chủ yếu là đường truyền
web → Render. Cache DB thêm 1 lượt RPC Supabase + 1 truy vấn theo khóa chính.
