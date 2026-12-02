# S4-D08 · Pool 30 CV để gán nhãn CV–JD 0–3 (EN-04)

Ngày 30/11/2026 · Duy · Issue #509 (EN-04 #412) · Script: `scripts/build_label_pool.py`

> **Kết quả:** pool sẵn sàng gán nhãn: **30 CV × 620 cặp** (423 tin khác nhau), chia cho 3 người
> (227 / 233 / 222 cặp, 62 cặp chấm chồng để đo kappa). Hướng dẫn 1 trang
> `docs/labeling/relevance_guide_v1.md`; công cụ là trang HTML 1 file chạy trên máy, không cần
> server. Mục tiêu tiếp theo: ≥ 50% cặp có nhãn trước review Sprint 5.

## 1. 30 CV

| Nhóm | Số CV | Nguồn | Vì sao |
|---|---|---|---|
| `r01`–`r10` | 10 | CV thật đã xin phép (bộ S3-D06), che PII | Văn bản thật, nhiều định dạng |
| `f01`–`f10` | 10 | CV mẫu giả `tests/fixtures/cv/samples` | 10 nghề IT phổ biến, cấp Mid |
| `s01`–`s10` | 10 | CV giả lập `tests/fixtures/cv/pool_personas.yaml` | Bù nhóm thiếu: Intern, Junior, Tech Lead, PM, chuyển ngành, IT Helpdesk, nhúng/IoT, game Unity, DBA, tư vấn ERP |

20 CV đầu đều khoảng 4 năm, nghề IT phổ biến: không có chúng, nhãn sẽ không thử được lọc cấp bậc
(câu 2 của hướng dẫn) và các ca nghề gần IT dễ bị gợi ý nhầm theo từ khóa.

## 2. Cách tạo cặp

Mỗi CV chạy đúng đường của `/match/jobs` (đọc CV → vector Workers AI → kho tin thật, chỉ đọc), lấy
**Top 10 của từng nguồn** rồi gộp, bỏ trùng:

| Nguồn | Là gì |
|---|---|
| `bm25` | Chỉ điểm từ khóa K (BM25 trên chức danh + kỹ năng) |
| `vector` | Chỉ điểm ngữ nghĩa E (max-cosine theo đoạn) |
| `hybrid` | Điểm H đang chạy trên web (K, M, E, X) |

| Cặp do | Số cặp |
|---|---|
| chỉ hybrid | 164 |
| chỉ vector | 121 |
| chỉ BM25 | 114 |
| BM25 + vector | 85 |
| cả 3 | 59 |
| BM25 + hybrid | 42 |
| vector + hybrid | 35 |

Mỗi CV 16–26 cặp (trung vị 20,5). 399/620 cặp chỉ một nguồn gợi ý: ba cách cho kết quả khá khác
nhau, nên nhãn sẽ phân biệt được cách nào tốt hơn (nDCG@10 mỗi nguồn tính trên cùng bộ nhãn).

Nội dung tin được **đóng băng** trong pool (tiêu đề, công ty, cấp, số năm, yêu cầu, ưu tiên, mô tả),
nên nhãn vẫn dùng được khi tin đóng. Tin chỉ có tiêu đề bị loại (0 tin ở lần chạy này).

## 3. Công cụ gán nhãn

- `assign` chia **trọn CV** cho một người (đỡ đổi ngữ cảnh), cân số cặp giữa 3 người, cộng 10% cặp
  ngẫu nhiên cho người thứ hai.
- Trang `label_<tên>.html`: CV bên trái, JD bên phải, phím 0–3, ghi chú, lưu trong trình duyệt,
  nút "Tải JSONL". **Không** có điểm, thứ hạng, nguồn (test kiểm tra trang không chứa `sources`).
- `merge` gộp file JSONL: nhãn mới nhất của mỗi người, % cặp đã có nhãn, kappa và kappa bậc hai trên
  cặp chấm chồng, nhãn vàng = nhãn thấp hơn khi hai người lệch (quy tắc "phân vân chọn thấp") →
  `reports/en04_label_progress.md`.

Riêng tư: pool, trang HTML, bảng mã CV nằm trong `data/eval/label_pool/` (không lên git). Gửi trang
cho Tùng, Thịnh qua tin nhắn riêng.

## 4. Kiểm thử

`tests/scripts/test_build_label_pool.py` (7 test): gộp nguồn giữ thứ hạng; xáo cặp ổn định theo seed;
chia việc không sót cặp, đúng 10% chấm chồng, không giao trùng; trang HTML không lộ nguồn và không vỡ
khi CV chứa `</script>`; kappa (đúng hết = 1, có trọng số phạt nhẹ lệch 1 bậc); merge lấy nhãn mới
nhất và nhãn thấp hơn; nội dung JD lấy theo section rồi mới đến toàn văn.

## 5. Còn lại

- Kết nối: lần chạy này dùng `DATABASE_URL` trong phiên chỉ đọc vì mật khẩu `matcher_ro` trên máy đã
  cũ; kết quả giống `matcher_ro` vì kho chỉ có tin crawl (1.711 tin mở, 0 tin HR / dán tay).
- Gán nhãn (S5-D08, 04/12/2026): 620/620 cặp có nhãn nhưng **do Claude chấm thay**, chưa có người
  chấm. Còn chờ Tùng, Thịnh chấm 62 cặp chấm chồng và Duy kiểm 60 cặp để có kappa người–người và
  kappa người–Claude: xem `docs/labeling/session_s5_d08.md`, mục "Việc còn lại".
