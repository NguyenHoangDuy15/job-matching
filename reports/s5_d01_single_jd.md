# S5-D01 · API `/match/single-jd`: chấm CV với một JD, cùng điểm với Top N

Ngày 30/11/2026 · Duy · Issue #514 (US-20 #413) · Đo: `scripts/bench_single_jd.py`

> **Kết quả:** AC "Cùng JD ở Top N và chấm lẻ ra cùng điểm" **đạt tuyệt đối**: 50/50 tin (5 CV
> thật × Top 10, kho 1.624 tin) chấm lẻ bằng cách chọn tin lệch **0,000000** điểm. Dán lại văn
> bản của chính các tin đó: lệch trung vị 0,20 điểm, 49/50 tin ≤ 3 điểm, lớn nhất 4,4 (do số năm
> trang nguồn ghi khác số năm trong văn bản). Chấm một JD dán khoảng 0,6 giây trên máy dev.

## 1. Vì sao "cùng điểm" là phần khó

K (từ khóa) và E (ngữ nghĩa) **không phải điểm tuyệt đối** mà là phân vị so với toàn kho: E =
0,88 nghĩa là CV gần tin này hơn 88% tin đang mở. Chấm lẻ phải so với **cùng kho, cùng thống kê
BM25, cùng model vector, cùng công thức phân vị** thì mới ra cùng điểm.

| Cách nhập | Cách chấm | Đo trên kho thật |
|---|---|---|
| Chọn tin đang mở | Lấy đúng phân vị K, E của tin trong kho RAM, chấm bằng `score_job()`: **cùng một hàm** với `rank()` của Top N | Lệch 0 (50/50) |
| Dán văn bản / tải file | Làm sạch → tách section → gắn kỹ năng (cùng `SkillLabeler` khi crawl) → số năm, cấp bậc → cắt đoạn + vector (cùng chunker, cùng model) → K bằng IDF của kho, E bằng max-cosine theo đoạn → phân vị so với kho | Lệch trung vị 0,20 |
| Tin đã đóng / hết hạn | Đọc nội dung tin (role `matcher_ro`) rồi chấm như văn bản, cảnh báo `job_closed` | — |

## 2. Thay đổi

| Phần | Thay đổi | Vì sao |
|---|---|---|
| `ranking/rank.py` | Tách `score_job()` khỏi vòng lặp `rank()`; Top N và chấm lẻ cùng gọi | Bảo đảm cùng điểm bằng cấu trúc code, không bằng sao chép |
| `api/match.py` | Tách `build_cv_input()` | Cùng CV ra cùng truy vấn BM25, cùng vector |
| `retrieval/bm25.py` | `KeywordIndex.external_raw()`: BM25 một văn bản ngoài kho bằng IDF, độ dài trung bình của kho, đúng công thức bm25s (Lucene) | Test: token của tin trong kho cho ra đúng điểm của tin đó |
| `ranking/percentile.py` | `percentile_of()`: phân vị một điểm "như thể chèn vào kho", so hòa có dung sai | Xem mục 3 |
| `ranking/single.py` | Chuẩn bị JD, `years_from_jd`, chấm ngoài kho, cảnh báo, bảng kỹ năng 3 nhóm | |
| `api/match_single.py` | Endpoint, nhận JSON và multipart | Body đúng như web S5-H01 đã dựng |
| Migration 0022 | `api.save_single_match`, `api.get_single_match` | Lịch sử (`kind = seeker_single`), JD dán là tin `user_paste` riêng tư |
| `config/seniority.yaml` | Nhận "Tester Lead", "Testlead", "(Lead)", "Analyst Leader" | S4-D06 lỗi 4; JD dán chỉ có tiêu đề để suy cấp bậc |

## 3. Lỗi tìm ra khi làm

1. **Phân vị lệch 0,17 khi nhiều tin hòa điểm.** bm25s lưu điểm dạng float32, điểm tính lại là
   float64; so bằng tuyệt đối không nhận ra hòa. Test với 14 tin cùng điểm bắt được; sửa bằng so
   có dung sai.
2. **Ghép cột section không có tiêu đề mục** (đường tin đã đóng): mọi dòng rơi vào Mô tả, kỹ năng
   bắt buộc thành "chỉ nhắc", M lệch tới 0,82. Sửa: `text_from_columns()` ghép kèm tiêu đề mục.
   Lệch H trung vị 1,60 → 0,20.
3. **Cấp bậc từ tiêu đề bỏ sót "Tester Lead", "(Lead)"** (đã biết từ S4-D06). Đã thêm mẫu.
   Còn lại: tin cũ trong kho vẫn mang cấp bậc suy bằng quy tắc cũ (vd "DevOps Engineer (Lead)"
   chưa là lead) cho tới khi chạy lại `scripts/rederive_jobs.py` trên Supabase.

## 4. Số đo (kho thật 1.624 tin, 5 CV × Top 10, ranker-v1.1)

| Chỉ số | Giá trị |
|---|---|
| Chọn tin: lệch H lớn nhất | **0,000000** (50/50) |
| Dán lại văn bản: lệch \|H\| trung vị / p90 / lớn nhất | 0,20 / 1,75 / 4,40 |
| \|ΔK\| lớn nhất · \|ΔM\| lớn nhất · \|ΔE\| lớn nhất | 0,002 · 0,000 · 0,031 |
| Cặp lệch X (trang nguồn ghi số năm khác văn bản) | 8/50 |
| Thời gian chuẩn bị JD (tách, gắn kỹ năng, cắt đoạn) | p50 27 ms |
| Thời gian chấm (gồm gọi Workers AI tính vector JD) | p50 552 ms, max 1.332 ms |

E lệch tối đa 0,031 vì vector tin trong kho lưu dạng `halfvec` (16 bit), vector JD dán là 32 bit.
Yêu cầu ≤ 5 giây (US-20) đạt trên máy dev; Render 0,1 CPU cần đo khi deploy (S5-H04).

## 5. Kiểm thử

- `tests/unit/test_single_jd.py` (19 test): **AC**: 10 tin Top N chấm lẻ bằng đúng điểm, 4 thành
  phần và trọng số; JD dán chấm và lưu riêng tư; file DOCX; lỗi 400 / 404 / 413 / 422 / 503; tin đã
  đóng; BM25 ngoài kho = trong kho, phân vị lệch ≤ 1/(n+1) khi nhiều tin hòa; số năm từ văn bản;
  làm sạch HTML.
- `db/tests/rls_test.sql` nhóm 8 (13 test): ghi lượt `seeker_single`; JD dán thành tin `user_paste`
  của chính mình, dán lại dùng lại tin; đọc lại lượt chấm; JD dán không có trong `api.v_open_jobs`;
  người khác không thấy JD dán, không đọc lượt chấm, không chấm bằng CV người khác; anon bị chặn.
  Chạy luồng CI trên Postgres local: 206/206 PASS.

## 6. Việc còn lại

- Tùng: chạy migration 0022 trên Supabase.
- Thịnh (S5-H04): nối 3 cách nhập theo `docs/api/match-single-jd.md`.
- Chạy `scripts/rederive_jobs.py` để kho dùng quy tắc cấp bậc mới (ghi production: cần duyệt).
