# S6-D06 · Kiểm thử lô 50 CV ẩn danh, tối ưu thời gian xử lý (#559, US-24)

Ngày 02/12/2026 · Duy

**Kết quả.** Lô 50 CV ẩn danh (47 CV tốt, 3 file lỗi cố ý) qua worker thật mất **4,2–6,4 giây**
(3 lượt, 2 vCPU, máy dev), đạt AC ≤ 60 giây. Cả 3 lượt: 47/47 CV đọc xong, 3/3 file lỗi báo đúng mã,
**không lộ PII nào**, bắt đủ kỹ năng chính (100%), số năm kinh nghiệm đúng 47/47. Trong lúc kiểm thử
tìm và sửa một lỗi đọc kỹ năng ở CV 2 cột, và tối ưu worker giảm khoảng 4 giây trên CV thật.

## Cách đo

- **Bộ dữ liệu:** `scripts/make_cv_batch.py` sinh 50 file theo seed cố định, không có CV thật:
  - 47 CV tốt rải 8 nhóm nghề × 5 cấp (thực tập → trưởng nhóm);
  - 4 định dạng: PDF 1 cột, PDF 2 cột, DOCX tiêu đề, DOCX bố cục 2 cột (27 PDF, 23 DOCX);
  - 3 file lỗi cố ý: PDF chỉ có ảnh (scan), PDF có mật khẩu, file hỏng;
  - PII giả có ghi lại: họ tên ghép ngẫu nhiên, email `@example.com`, SĐT `0912 000 3xx`, ngày sinh,
    địa chỉ, LinkedIn. Có thêm bản ZIP để thử đường tải 1 file ZIP.
- **Chạy:** `scripts/qa_cv_batch.py` dùng worker thật (`CvBatchWorker` + `ParsePool` có timeout cứng
  + Workers AI bge-m3); hàng đợi, DB và Storage giả trong RAM (không ghi Supabase).
- **Thời gian tính** từ lúc worker khởi động (gồm nạp mô hình) tới khi cả 50 CV có trạng thái cuối.
  Không tính thời gian HR tải file lên (phụ thuộc mạng của HR).
- **Kiểm PII trên mọi thứ được lưu hoặc gửi ra ngoài:** `text_redacted`, các mục, hồ sơ, và nội dung
  các đoạn gửi Workers AI. Kiểm chứng ngược: chạy phép kiểm trên văn bản gốc chưa che thì bắt được
  lộ ở 47/47 CV, đủ 6 loại PII, nên kết quả "0 lần lộ" là đáng tin.

## Kết quả (3 lượt, 2 vCPU)

| Lượt | Tổng | Nạp mô hình | Đọc CV | Vector hóa | CV xong p50 / p95 |
|---:|---:|---:|---:|---:|---|
| 1 | 6,4 s | 1,1 s | 0,9 s | 5,1 s | 3,8 / 6,4 s |
| 2 | 5,3 s | 1,0 s | 0,9 s | 4,1 s | 3,8 / 5,3 s |
| 3 | 4,2 s | 1,0 s | 0,9 s | 3,0 s | 3,1 / 4,2 s |

| Kiểm tra | Kết quả |
|---|---|
| CV tốt đọc xong | 47/47 |
| File lỗi báo đúng mã, không làm hỏng lô | 3/3: `ocr_required` (scan), `encrypted` (mật khẩu), `corrupt_file` (hỏng) |
| PII còn trong dữ liệu lưu / gửi Workers AI | 0 |
| Kỹ năng chính bắt được | 100% (trước bản sửa: 95,3%) |
| Số năm kinh nghiệm sai ≤ 1 năm | 47/47 |
| 1 vCPU (cấu hình Cloud Run cũ), 2 lượt | 6,0–6,8 s, mọi kiểm tra đạt |

CV giả lập ngắn (1 trang) nên đọc nhanh hơn CV thật. Trên 50 CV thật (bộ S6-D03), sau tối ưu: 10,3–14,1 s.

## Lỗi tìm ra và đã sửa

**CV ghi mỗi kỹ năng một dòng bỏ sót kỹ năng nhập nhằng.** 11/11 CV dạng DOCX bố cục 2 cột thiếu đúng 1
kỹ năng: "Dart" (CV Mobile) hoặc "Excel" (CV BA). Hai từ này được đánh dấu nhập nhằng trong từ điển,
chỉ nhận khi cùng dòng có từ ngữ cảnh hoặc kỹ năng khác đứng cạnh. Một dòng chỉ có "Dart" trong mục
Kỹ năng không thỏa điều kiện nào. Kiểu "mỗi kỹ năng một dòng" rất phổ biến ở CV 2 cột.

Sửa: `SkillMatcher.find_item` coi mỗi dòng trong mục Kỹ năng là một mục danh sách (như cách đọc danh
sách kỹ năng của tin tuyển dụng): nhận từ nhập nhằng khi nó chiếm **cả dòng**, vẫn giữ dạng chữ bắt
buộc ("dart" viết thường không nhận), cụm loại và từ veto. Ngoài mục Kỹ năng không đổi. Đối chiếu 30
CV của tập nhãn EN-04: kỹ năng trích ra không đổi ở CV nào.

## Tối ưu: vector hóa chạy chồng với đọc CV

Vector hóa là chờ mạng Workers AI, đọc CV là việc CPU; trước đây hai bước chạy lần lượt theo từng lô.
`CvBatchWorker.run_until_empty` giờ vector hóa lô k ở luồng nền trong lúc đọc lô k+1, rồi mới ghi lô
k. Ghi DB và đọc hàng đợi vẫn ở luồng chính, đúng thứ tự lô; model lỗi vẫn chỉ cho lô đó thử lại.

| 50 CV thật, 2 vCPU (xen kẽ để cùng điều kiện mạng) | Tuần tự | Chạy chồng |
|---|---:|---:|
| Cặp lượt 1 | 18,1 s | **14,1 s** |
| Cặp lượt 2 | 14,3 s | **10,3 s** |

## Chưa đo được: lô thật trên production

Phép đo trên chạy worker thật ở máy dev. Chưa đo được toàn tuyến trên production vì **chưa có gì chạy
worker đọc lô CV**: CV vào hàng đợi `cv_parse` (migration 0033) nhưng không có workflow, lịch hay lời
gọi nào chạy `scripts/run_cv_parse_worker.py`. S6-T02 chỉ có script deploy Cloud Run, mà nhóm không
dùng GCP (không có tài khoản thanh toán; crawl và dọn CV đều chạy bằng GitHub Actions, xem
`docs/deploy/crawl-job.md`).

Hướng sửa: chạy worker bằng **GitHub Actions** như worker dọn CV, kích hoạt **ngay** khi HR tải xong
lô (lịch chạy tối thiểu 5 phút một lần và hay trễ, không đạt 60 giây). Runner khởi động nhanh: lượt
CI gần nhất chờ 2 s, checkout + cài thư viện ~5 s; cộng xử lý 50 CV (4–14 s trên máy dev) vẫn dưới
60 s. Cần thêm secret `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` cho repo (worker dọn CV cũng đang
thiếu hai secret này).

## Chạy lại## Chạy lại

```bash
uv run python scripts/make_cv_batch.py --zip      # sinh lô vào data/qa/ (không lên git)
uv run python scripts/qa_cv_batch.py --workers 2 --runs 3
uv run python scripts/bench_cv_batch.py --workers 2 [--no-pipeline]   # 50 CV thật, so tối ưu
```
