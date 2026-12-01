# S5-D05 · Test nhất quán điểm Top N – chấm 1 JD; test JD không có kỹ năng

Ngày 02/12/2026 · Duy · Issue #525 (US-20 #413) · Test: `tests/unit/test_score_consistency.py`

> **Kết quả:** AC "Test tự động xanh" **đạt**: 11 test mới, toàn bộ 1.075 passed, chạy trong CI.
> Khi viết test phát hiện và sửa 1 lỗi: **chọn một tin có sẵn mà tin không có kỹ năng thì API
> không báo "Không đủ thông tin kỹ năng"** (trái AC US-20). Dữ liệu thật: đường chọn tin lệch 0
> với Top N trên 50 tin.

## 1. AC nào được test nào bảo vệ

| AC US-20 | Test | Kiểm |
|---|---|---|
| Cùng JD cho cùng điểm ở cả hai nơi | `test_choose_job_equals_top_n_all_ranks` | 43 tin, **mọi hạng** (cả ngoài Top 10): chấm lẻ ra đúng `score`, `components`, `weights_used` như `/match/jobs` |
| | `test_order_independent` | Chấm lẻ **trước** Top N, chấm lại lần 2: không đổi (cache tín hiệu dùng chung không làm lệch) |
| | `test_pasted_text_matches_in_corpus_formula` | 24 tin dựng như bước crawl; dán lại văn bản của chính tin đó: **M, X bằng hệt**, BM25 thô bằng hệt, K và E lệch ≤ 1/(n+1), H lệch ≤ 100/(n+1) |
| Cùng thang 0–100 | `test_same_scale_and_weights_sum_to_one` | Cả hai đường: 0 ≤ H ≤ 100, trọng số cộng lại bằng 1 |
| JD không trích được kỹ năng → báo "Không đủ thông tin kỹ năng", tính trên thành phần còn lại | `test_pasted_jd_no_skills`, `test_file_jd_no_skills` | Dán / tải DOCX: 200; cảnh báo `no_skills` bắt đầu "Không đủ thông tin kỹ năng"; M = null, trọng số không có M và tổng 1; có `components_dropped`; vẫn có điểm 0–100; bảng kỹ năng rỗng |
| | `test_corpus_job_no_skills` | **Chọn tin** không có kỹ năng: cũng báo, và vẫn cùng điểm Top N (test này fail trước khi sửa) |
| | `test_few_skills_warning` | JD có kỹ năng: không báo `no_skills`, M có giá trị |
| | `test_no_skills_tier3_rescues` | Tầng 3 (S5-D04) tìm được kỹ năng: không còn `no_skills`, M có giá trị |
| | `test_no_skills_tier3_down` | Tầng 3 lỗi (503): vẫn 200, vẫn báo `no_skills`, vẫn có điểm |

## 2. Lỗi tìm thấy và sửa

`warnings_for` (`src/ranking/single.py`) chỉ đếm kỹ năng khi có JD dán / file. Đường "chọn tin"
không có JD dán nên tin 0 kỹ năng không có cảnh báo. Nay số kỹ năng lấy từ tin trong kho khi chọn
tin. Đã kiểm: bỏ phần sửa thì `test_corpus_job_no_skills` fail.

## 3. Dữ liệu thật (`scripts/bench_single_jd.py`, 5 CV thật × Top 10, kho 1.586 tin)

| Đường | Lệch so với Top N |
|---|---|
| Chọn tin | **0** trên 50/50 tin |
| Dán lại văn bản tin | \|ΔH\| trung vị 0,25 · p90 1,71 · lớn nhất 4,20 · 49/50 ≤ 3 điểm |
| Từng thành phần (dán) | ΔK ≤ 0,002 · ΔM = 0 · ΔE ≤ 0,039 · ΔX ≤ 0,43 |

Lệch của đường dán **gần như toàn bộ ở X**: khi crawl, cấp bậc và số năm lấy từ ô có cấu trúc của
trang nguồn ("Lead", "5 năm"), văn bản dán không có ô đó (9 cặp tin có X, bản dán không có). Hạn
chế đã biết từ S5-D01 (lúc đó trung vị 0,20). Thời gian: chuẩn bị JD p50 25 ms, chấm p50 379 ms.

## 4. Còn lại

- Giao diện hiện câu `message_vi` của `no_skills`: phần S5-H02/H04 của Thịnh (API đã trả đúng).
- JD dán có thể được Tầng 3 thêm kỹ năng mà bản crawl của cùng tin (gắn trước khi có Tầng 3)
  không có; chỉ xảy ra với tin < 3 kỹ năng.
