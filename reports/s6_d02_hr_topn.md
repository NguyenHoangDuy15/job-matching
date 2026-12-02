# S6-D02 · Lưu kết quả, Top N + lọc không chấm lại (#546, US-25)

> **Kết quả:** đổi N / lọc qua RPC `api.hr_ranked_top`: p95 phía DB **1,5–3,0 ms** (200 JD × 5
> lượt chấm × 50 CV, 16 tổ hợp N × bộ lọc), cộng một vòng mạng tới Supabase p95 87 ms → **≤ 90 ms**,
> AC ≤ 300 ms. Trang FE hiện tại đổi N ở client nên không gọi mạng. View FE đang đọc nhanh hơn
> 3 lần (p95 123 → 40 ms). Gọi chấm lại khi đầu vào không đổi → trả lần cũ, không tính lại.

## Trước khi sửa

| # | Vấn đề | Hậu quả |
|---|---|---|
| 1 | Bấm "Chấm" lần nữa luôn chấm lại cả 50 CV | Tốn 0,6–1,2 s (dev), nhiều giây trên Render 0,1 CPU, sinh thêm lượt chấm giống hệt |
| 2 | Không có cách lấy Top N + lọc phía server | Xuất CSV / màn khác phải tự tải hết rồi lọc |
| 3 | View tìm lần chấm mới nhất bằng `DISTINCT ON` trên mọi lượt chấm | Lọc `job_id` không đẩy vào trong: sắp xếp lại mọi lượt chấm cho từng dòng (p95 123 ms ở 1.000 lượt) |
| 4 | Không biết có CV mới đọc xong sau lần chấm | HR xem bảng xếp hạng cũ mà không biết thiếu ứng viên |

## Đã làm

1. **Không chấm lại khi đầu vào không đổi.** `ranking.hr_rank.input_fingerprint` = sha256 của JD
   (nội dung, kỹ năng + mức, số năm, cấp bậc), hồ sơ từng CV (chức danh, số năm, mục đã đọc,
   kỹ năng + mức bằng chứng; không theo thứ tự), engine `hr-rank-v2+<ranker>` và **ngày** của
   kho tin (phân vị K/E trôi nhẹ khi kho đổi, nên dùng lại tối đa trong ngày). Lưu ở
   `app.match_requests.input_hash`; `hr_get_rank_inputs` trả `last_rank`; trùng → API trả lần
   cũ (`cached: true`), `force: true` để chấm lại.
2. **`api.hr_ranked_top(job_id, top_n, min_years, skills, status)`**: Top N + lọc bằng SQL trên
   lần chấm gần nhất, không chấm lại; lọc kỹ năng đúng quy tắc FE `candidateHasSkill` (có trong
   CV hoặc khớp trong gap strong/weak) để hai nơi ra cùng kết quả. Trả `filtered`,
   `ranked_total`, `unranked_parsed` (CV parsed chưa có trong lần chấm).
3. **View nhanh hơn**: lần chấm mới nhất tìm bằng `NOT EXISTS` + index
   `match_requests_hr_latest_idx (job_id, created_at desc, id desc)`; giữ nguyên cột cho FE.
4. Migration `0042_hr_rank_topn.sql` (cần 0041), tài liệu `docs/api/hr-rank.md` cho FE.

## Số đo (`scripts/bench_hr_topn.py`, Postgres local, RLS bật, JWT HR)

| Truy vấn | p50 | p95 |
|---|---:|---:|
| `hr_ranked_top`, 16 tổ hợp N ∈ {5, 10, 20, tất cả} × {không lọc, năm KN, kỹ năng, trạng thái} | 1,1–2,0 ms | 1,5–3,0 ms |
| View `v_hr_ranked_candidates` một JD (bản 0041, `DISTINCT ON`) | 117 ms | 123 ms |
| View `v_hr_ranked_candidates` một JD (bản 0042, `NOT EXISTS`) | 38 ms | 40 ms |
| Một vòng mạng máy dev → Supabase (`select 1`, chỉ đọc) | 72 ms | 87 ms |

Dữ liệu thử: 200 JD × 50 CV (8 kỹ năng) × 5 lượt chấm = 50.000 dòng `match_results`. Supabase chưa
có JD HR thật (02/12) nên đo trên Postgres local với cùng migration; thời gian mạng đo riêng.

## Kiểm thử

| Kiểm | Kết quả |
|---|---|
| `tests/unit/test_hr_topn.py` (4 test) | Dấu vân tay ổn định, không theo thứ tự, không theo vector; đổi khi JD/CV/engine/ngày đổi; gọi lại → `cached`, không lưu thêm; `force` / CV mới / sửa JD → chấm lại |
| RLS local (318 test, 8 test mới nhóm 16c) | Top N, lọc kỹ năng theo gap, năm KN, trạng thái, `top_n` > 50 bị từ chối, `unranked_parsed`, `last_rank`; HR B / seeker / anon bị chặn |
| Migration 0042 chạy lại lần 2 | Không lỗi |
| `pytest` toàn bộ | 1159 passed, 26 skipped |

## Còn lại

- Chạy 0041 rồi 0042 trên Supabase trước khi deploy API (ghi production: cần duyệt).
- FE (Tùng, S6-T04): hiện "Có X CV mới — Chấm lại" từ `unranked_parsed`; nút "Chấm lại" gửi
  `force: true`. Đổi N tiếp tục cắt ở client (đã đạt AC), hoặc chuyển sang `hr_ranked_top`.
