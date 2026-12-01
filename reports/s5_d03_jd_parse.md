# S5-D03 · API `/jd/parse` cho HR: kỹ năng bắt buộc/ưu tiên, số năm kinh nghiệm, cấp bậc

Ngày 01/12/2026 · Duy · Issue #519 (US-23 #416) · Đo: `scripts/bench_jd_parse.py`

> **Kết quả:** AC "Trả kết quả ≤ 10 giây" **đạt**: trên 50 tin thật p95 **44 ms**, chậm nhất
> 118 ms; 10 file DOCX/PDF đọc được cả 10, chậm nhất 122 ms. Kỹ năng trùng với dữ liệu đã gắn khi
> crawl: precision 0,992, recall 1,0, mức bắt buộc/ưu tiên trùng 99,8%.

## 1. Cách làm và lý do

| Phần | Cách | Vì sao |
|---|---|---|
| Kỹ năng | Dùng lại `prepare_jd` (S5-D01): tách mục → `SkillLabeler` (từ điển + luật + mô hình Tầng 2) | Cùng bộ gắn kỹ năng với tin crawl và JD dán: HR thấy đúng thứ hệ thống dùng để so khớp |
| Câu trích | `snippet()` của S5-D02, tô vàng tên kỹ năng | HR thấy máy đọc kỹ năng từ câu nào, dễ quyết định giữ / bỏ |
| Kỹ năng "chỉ nhắc" | Trả riêng `mentioned[]` (ở Mô tả, không ở Yêu cầu/Ưu tiên) | Không tự đưa vào tiêu chí lọc, nhưng gợi ý để HR thêm |
| Số năm | Thêm cận trên của khoảng ("3–5 năm", "3 đến 5 năm") → `years_exp_min/max` + câu trích | Form HR cần khoảng; chấm điểm vẫn chỉ dùng số tối thiểu |
| Nhiều mức số năm | Form HR lấy **mức lớn nhất** ("10+ năm, trong đó 4+ năm kiến trúc" → 10); chấm điểm (X) giữ mức nhỏ nhất như S5-D01 | Ứng viên phải đạt mọi mức JD nêu. Thấy khi kiểm tay 23 tin lệch số năm |
| Cấp bậc | Tiêu đề → dòng "Cấp bậc: / Level: …" trong JD → số năm; trả `seniority_method` | HR hay ghi dòng "Cấp bậc"; tin crawl có ô này riêng nên trước đây không cần |
| Quyền | Chỉ `hr` / `admin` đang hoạt động (claim JWT); tài khoản chờ duyệt / khóa đã chặn ở `verify_token` | US-23 là chức năng HR |
| Không ghi DB | Web S5-T05 lưu thẳng `core.jobs` (origin `hr`) + `core.job_skills` qua Supabase | RLS công ty đã có (S5-T01), không cần migration, không thêm quyền cho API |
| Tốc độ | Không gọi mạng / LLM; bộ gắn kỹ năng (~190 MB) nạp ở lượt gọi đầu (1,3 giây), không nạp lúc khởi động | AC ≤ 10 giây; Render chỉ 512 MB RAM (sự cố 01/12, PR #715) |

Đã tách phần đọc JD dùng chung (`api/jd_input.py`: lỗi, đọc file ≤ 5 MB, nạp bộ gắn kỹ năng) cho
`/match/single-jd` và `/jd/parse`: cùng mã lỗi, cùng thông báo tiếng Việt.

## 2. Đo trên 50 tin thật (seed 519)

| Chỉ số | Kết quả |
|---|---|
| Thời gian, văn bản dán | p50 11,5 ms · p95 43,9 ms · max 117,6 ms |
| Thời gian, file (5 DOCX + 5 PDF) | 10/10 đọc được · p50 34 ms · max 122 ms |
| Kỹ năng so với `core.job_skills` đã lưu | precision 0,992 · recall 1,0 · mức trùng 99,8% |
| Có số năm | 40/50 tin |
| Cấp bậc trùng dữ liệu đã lưu | 30/37 |
| Không nhận diện kỹ năng nào | 1/50 (tin không phải IT, có cảnh báo `no_skills`) |

**Kiểm tay phần lệch:**
- Số năm khác giá trị đã lưu 23/49 tin: phần lớn **không phải lỗi**. Giá trị đã lưu lấy từ ô có cấu
  trúc của trang nguồn (VietnamWorks lưu 0,8 / 3,1 / 5,1 theo khoảng tháng), không từ văn bản.
  Lỗi thật đã sửa: "Ít nhất 5 năm…, trong đó 3 năm quản lý" ra 3 (nay 5); "10+ years…, 4+ years in
  Solution" ra 4 (nay 10). Còn sót: "3+ years in IT" (không có chữ "experience") chưa bắt được.
- Cấp bậc lệch 7/37: 6 tin lấy cấp bậc từ ô của nguồn (VD "Trưởng phòng") mà văn bản JD không có;
  HR dán JD có dòng "Cấp bậc" thì API đọc được (`jd_level`).

## 3. Kiểm thử

- `tests/unit/test_jd_parse.py` (21 test): kỹ năng bắt buộc/ưu tiên/chỉ nhắc, câu trích tô đúng
  tên kỹ năng, cấp bậc theo tiêu đề → dòng "Cấp bậc" → số năm, khoảng số năm (5 mẫu), mức lớn nhất
  cho HR, cảnh báo, JD 20 nghìn ký tự < 1 giây; API: HR 200, admin 200, seeker 403, HR chờ duyệt
  403, thiếu token 401, lỗi 400 / 422 / 413, file DOCX, chạy được khi kho tin chưa nạp.
- Toàn bộ: 1.050 passed; test S5-D01 giữ nguyên sau khi tách `api/jd_input.py`.

## 4. Việc còn lại

- Tùng (S5-T05): form tạo JD theo `docs/api/jd-parse.md` (mục "Lưu").
- Đo lại trên Render sau khi deploy; nếu Render ngủ sau 15 phút thì lượt đầu có thể > 10 giây.
- S5-D04 (Tầng 3 LLM): JD lạ < 3 kỹ năng sẽ có thêm kỹ năng từ LLM (`extractor = 'llm'`).
