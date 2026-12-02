# S6-D03 · Worker đọc lô CV: parser chung, đọc song song, vector hóa gộp (#547, US-24)

> **Kết quả:** 50 CV thật (PDF/DOCX) qua worker thật (ParsePool + Workers AI bge-m3) mất
> **18,1 giây với 1 tiến trình** và **23,5 giây với 2 tiến trình** (máy dev, 02/12), AC ≤ 60 giây.
> Cách cũ (mỗi CV một lượt gọi model) mất 41,4 giây trên cùng bộ CV.

## Vấn đề của worker S6-T02 trước khi sửa

| # | Vấn đề | Hậu quả |
|---|---|---|
| 1 | Cắt đoạn CV bằng tokenizer bge-m3 (mặc định `bge_m3_counter`), API cắt bằng `approx_tokens` | Cùng CV ra **đoạn khác nhau**: vector worker lưu ở `app.cv_chunks` không khớp đoạn API cần → API vector hóa lại (≈ 350 ms/CV), E của HR và ứng viên lệch nhau (chặn AC S6-D01). Worker còn phải tải tokenizer ~400 MB lúc khởi động |
| 2 | Thứ tự kỹ năng trong đoạn tóm tắt theo thứ tự bộ đọc tìm thấy, API theo `slug` | Đoạn tóm tắt lệch dù cùng kỹ năng |
| 3 | Mỗi CV một lượt gọi Workers AI (50 CV = 50 request) | Thời gian chờ mạng chiếm 3/4 tổng thời gian |
| 4 | Đọc CV tuần tự; tham số `--workers` có nhưng không dùng | Không tận dụng vCPU |
| 5 | `parse_cv` chạy ngay trong tiến trình worker, không có timeout cứng | PDF làm treo PDFium giữ Cloud Run Job tới hết `task-timeout` 900 giây, cả lô đứng |
| 6 | Không có embedder thì worker lỗi `AttributeError` giữa chừng | CV kẹt ở `parsing` |

## Đã sửa

1. **Hàm cắt đoạn chung** `embedding.chunker.cv_record_chunks(sections, target_title, skills)`:
   kỹ năng sắp theo `skill_id` (đúng `order by slug` của RPC; đã kiểm collation `en_US.UTF-8`
   của Supabase cho 384 slug trùng thứ tự Python), đếm token `approx_tokens`. API
   (`api.match.cv_chunk_list`) và worker cùng gọi hàm này → đoạn **giống hệt**, phía ứng viên
   không đổi gì.
2. **`CvBatchWorker.process_batch`** chia 4 bước:
   1. kiểm message / tenant / SHA, chuyển `parsing` (tuần tự, chung kết nối DB);
   2. tải file + đọc CV **song song** `workers` luồng, mỗi luồng gọi `ParsePool.run`
      (tiến trình riêng đã nạp mô hình, **timeout cứng 60 giây**: quá thì kill tiến trình,
      CV `retry` → sau 3 lần `retry_exhausted`). Bước này không chạm DB;
   3. cắt đoạn + **một lượt vector hóa cho cả lô** (embedder tự chia ≤ 50 đoạn / request).
      Model lỗi hoặc trả thiếu vector → cả lô `queued`, giữ message để thử lại, không ghi lệch
      đoạn ↔ vector;
   4. ghi từng CV trong giao dịch riêng, xóa message.
   `process_message` giữ nguyên (lô 1 message) nên các test S6-T02 không đổi.
3. **Thời gian từng bước** trong `RunSummary.stats` (admit / parse / embed / commit / wall, số lượt
   gọi model, số đoạn), ghi ở log `cv_worker_done` để theo dõi trên Cloud Run.
4. **Entry point** `scripts/run_cv_parse_worker.py`: `--workers` mặc định = số vCPU,
   `--parse-timeout` (60 giây), `--batch-size` mặc định 10, dừng sớm khi thiếu embedder.
5. **Cloud Run Job** (`scripts/deploy_cv_worker_job.sh`): mặc định **2 vCPU / 2 GiB**, lô 10.
   Mỗi tiến trình đọc CV ~190 MB RSS sau khi nạp mô hình → 2 tiến trình dư trong 2 GiB.
   *Chưa triển khai lại*: cần chạy script với project GCP thật.

Không truyền `known_names` (tên ứng viên) cho bộ che PII: `candidate_label` / `original_name` là
nhãn và tên file HR đặt, không chắc là họ tên; bộ che PII (Presidio + luật) vẫn chạy như phía
ứng viên.

## Số đo (`scripts/bench_cv_batch.py`, 50 CV từ 30 file thật, máy dev)

| Cấu hình | Lượt gọi model | Đọc CV | Vector hóa | Tổng (kể cả nạp mô hình) |
|---|---:|---:|---:|---:|
| Cũ: 1 tiến trình, mỗi CV một lượt | 50 | 9,0 s | 31,3 s | **41,4 s** |
| Mới: 1 tiến trình, lô 10 | 5 | 8,0 s | 9,0 s | **18,1 s** |
| Mới: 2 tiến trình, lô 10 | 5 | 4,3 s | 17,9 s* | **23,5 s** |

337 đoạn, 50/50 CV `parsed`. *Thời gian Workers AI dao động 9–18 giây cho cùng 337 đoạn giữa các
lần chạy (mạng / hàng đợi phía Cloudflare); đọc CV giảm gần một nửa khi có 2 tiến trình. Cloud Run
1 vCPU chậm hơn máy dev, nên chọn 2 vCPU để giữ biên dưới 60 giây kể cả khởi động lạnh.

## Test

`tests/unit/test_cv_batch_s6d03.py` (7 test, không gọi mạng):

| Test | Kiểm |
|---|---|
| `test_worker_chunks_equal_api_chunks` | Đoạn worker ghi = đoạn API tự cắt từ cùng hồ sơ |
| `test_record_chunks_sorted_by_skill_id_and_never_loads_tokenizer` | Không nạp tokenizer bge-m3, kỹ năng theo slug |
| `test_batch_embeds_whole_lot_in_one_call_and_maps_vectors_back` | 10 CV → 1 lượt gọi model, vector đúng đoạn đúng CV |
| `test_parse_runs_in_parallel_up_to_workers` | 4 luồng đọc cùng lúc, nhanh hơn tuần tự |
| `test_bad_file_in_lot_does_not_block_others_and_order_is_kept` | File hỏng không chặn lô, kết quả đúng thứ tự |
| `test_embedder_error_or_short_answer_retries_whole_lot_without_deleting` | Model lỗi / thiếu vector → thử lại, không xóa message |
| `test_parse_timeout_is_retry_then_exhausted_after_limit` | Đọc quá hạn → thử lại → quá 3 lần thì lưu trữ |

Toàn bộ: `pytest` 1144 passed, 26 skipped; `ruff` sạch.

## Còn lại

- Triển khai lại Cloud Run Job (2 vCPU) và đo 50 CV trên lô thật của một công ty thử nghiệm
  (ghi Supabase production: cần duyệt).
- S6-D01 dùng lại vector `app.cv_chunks` (đoạn đã đồng nhất) khi chấm `/match/hr-rank`.
