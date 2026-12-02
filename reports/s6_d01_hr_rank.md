# S6-D01 · HR xếp hạng bằng engine chung, K/E phân vị theo kho (#541, US-25)

> **Kết quả:** 20 JD thật × 50 CV thật = **1.000 cặp, điểm H lệch 0** giữa HR xếp hạng
> (`/match/hr-rank`) và ứng viên dán đúng JD đó (`/match/single-jd`). K, M, E, X lệch tối đa
> 0,00005 (HR lưu 4 chữ số thập phân). Chấm cả lô 50 CV trên kho 1.564 tin: trung vị 0,64 giây,
> chậm nhất 1,23 giây (máy dev, 02/12, gồm 1 lượt vector hóa JD).

## So với engine cũ (S6-T04) trên cùng dữ liệu

Cùng 20 JD thật × 50 CV thật, engine cũ chạy như trên server (E luôn rỗng do lỗi #3 bên dưới):

| | Engine cũ | Engine mới |
|---|---:|---:|
| \|H của HR − H ứng viên dán cùng JD\|, trung bình | 16,8 điểm | 0 |
| Lệch lớn nhất | 47,7 điểm | 0 |
| Top 5 của HR trùng top 5 phía ứng viên (trung bình) | 2,15/5 | 5/5 |

## Vấn đề của bản S6-T04 trước khi sửa

| # | Vấn đề | Hậu quả |
|---|---|---|
| 1 | K = đếm từ trùng giữa JD và văn bản CV, không phải BM25 | Khác thang với phía ứng viên |
| 2 | E = cosine thô, chiều JD → CV, trung bình trên vector JD | Không phải phân vị theo kho, khác chiều |
| 3 | Đọc `cv_cache._embedder` (thuộc tính thật tên `embedder`) | E **luôn rỗng** trên server, H chỉ còn K/M/X |
| 4 | `corpus_size` ghi số CV, nhưng cột này là số tin trong kho dùng tính phân vị | Sai nghĩa so với `/match/jobs` |
| 5 | Không cần kho tin: chấm được cả khi kho chưa nạp | Điểm không có mốc so sánh |

## Cách làm

JD của HR không nằm trong kho tin, nên chấm **như JD dán ở /match/single-jd** (S5-D01): K = BM25
bằng IDF của kho, E = max-cosine đoạn CV → JD, cả hai lấy **phân vị so với toàn kho**
(`percentile_of`), M, X, H bằng `score_job`.

1. `ranking.single.prepare_hr_job(row)`: ghép cột section thành văn bản (`text_from_columns`, như
   khi ứng viên dán), **tách section lại bằng cùng bộ tách** (bench thật bắt được: dòng kết thúc
   bằng ":" bị bộ tách coi là tiêu đề, dùng thẳng cột DB thì lệch K/E 2/(n+1)), dựng token + đoạn
   bằng phần chung `_materialize` với `prepare_jd`. Kỹ năng, số năm, cấp bậc lấy từ DB (HR đã
   duyệt, có thể sửa tay); thiếu thì suy như JD dán.
2. `ranking.rank.cv_input_from_profile`: hàm chung dựng CvInput từ hồ sơ (Top N, chấm 1 JD, HR).
3. `ranking.single.jd_vectors` + `score_external(..., jd_vecs=...)`: vector JD tính **một lần**
   cho cả lô.
4. `ranking.hr_rank`:
   - `resolve_cv_vectors`: dùng lại vector `app.cv_chunks` khi nội dung đoạn khớp đúng đoạn API
     cắt (đoạn đã đồng nhất từ S6-D03), CV thiếu / lệch / khác model thì vector hóa **gộp một
     lượt**; model lỗi → E không xác định, H chia lại trọng số (như /match/jobs).
   - `rank_hr_candidates(snapshot, jd, candidates, ...)`: giữ nguyên đầu ra cho FE / S6-T05
     (`gap` 3 nhóm, thứ tự hòa điểm -H, -M, -K, -X, -E, -năm KN, cv_id); giải thích ngắn dùng
     chung `explain` với phía ứng viên.
5. API `/match/hr-rank` (giữ đường dẫn, FE không đổi): cần kho tin (`engine_warming` 503 khi đang
   nạp), dùng chung cache tín hiệu K/E với Top N, header `Server-Timing`, trả `corpus_size`.
   `engine_version` = `hr-rank-v2+<ranker>`.
6. Migration `0041_hr_rank_engine.sql`:
   - `api.hr_get_rank_inputs`: JD thêm `work_mode`; kỹ năng có khóa `skill_id`; CV trả `sections`,
     đoạn kèm `content` + `model`; bỏ `text_redacted` (nhẹ hơn khi trả 50 CV).
   - `api.hr_save_rank_results(..., p_corpus_size)`: `corpus_size` = số tin trong kho.
   - `api.v_hr_ranked_candidates`: `ranked_total` lấy từ `top_n` (giữ nghĩa cũ cho FE), thêm cột
     `corpus_size` ở cuối.

## Kiểm chứng

| Kiểm | Kết quả |
|---|---|
| `tests/unit/test_hr_rank.py` (13 test) | Qua |
| · cùng cặp CV–JD = phía ứng viên, 6 JD × 5 CV, kho 24 tin | H, K, M, E, X, giải thích bằng nhau |
| · qua API: `/match/hr-rank` = `/match/single-jd` dán cùng JD | Bằng nhau, E có giá trị |
| · phân vị theo kho, không theo lô | Thêm/bớt CV khác không đổi điểm |
| · dùng lại vector đã lưu, vector hóa phần thiếu trong 1 lượt | 1 dùng lại, 3 vector hóa, 1 lượt gọi |
| · quyền, kho đang nạp, chưa có CV parsed | 403 / 503 / 422 |
| RLS local (310 test, 4 test mới nhóm 16b) | Qua; migration chạy lại lần 2 không lỗi |
| `scripts/bench_hr_rank.py` (kho thật, CV thật) | 1.000 cặp, H lệch 0 |
| `pytest` toàn bộ | 1155 passed, 26 skipped |

Bench chỉ đọc (`matcher_ro`), không ghi DB. Supabase chưa có JD HR thật (0 tin `origin='hr'` ngày
02/12) nên "JD HR" được mô phỏng đúng đường S5-T05: tin thật → gợi ý `/jd/parse` → bản ghi HR.

## Còn lại

- Chạy `0041_hr_rank_engine.sql` trên Supabase (ghi production: cần duyệt). Trước khi chạy, API
  mới gọi `hr_save_rank_results` với `p_corpus_size` sẽ lỗi → triển khai API **sau** migration.
- Đo trên Render (0,1 CPU): lượt đầu tính K/E 50 CV trên toàn kho, ước 5–10 lần chậm hơn máy dev.
- "Cùng JD" nghĩa là cùng nội dung **và cùng danh sách kỹ năng**: HR sửa tay kỹ năng thì M khác
  JD dán (đúng thiết kế, HR biết rõ JD của mình hơn bộ gắn kỹ năng).
