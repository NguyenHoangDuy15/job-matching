# S5-D06 · Thử 10 JD từ trang khác với CV của nhóm, sửa lỗi

Ngày 03/12/2026 · Duy · Issue #531 (US-20 #413) · Chạy: `scripts/try_external_jd.py`

> **Kết quả:** AC "Ghi chú 10 trường hợp" **đạt** (bảng dưới). 10/10 trường hợp chấm được, mỗi
> lượt ≤ 1,8 giây (AC US-20 ≤ 5 giây). Tìm thấy 4 lỗi, **sửa 3** (tiêu đề mục có emoji, tiêu đề
> "Job Requirement" / "Desirable Qualifications", số năm "2 years as …"); 1 lỗi để anh duyệt
> (SOLID gắn nhầm từ "Solid understanding", cần sửa từ điển).

## 1. Cách làm

- **Nguồn:** 10 tin công khai từ các trang **không nằm trong kho crawl** (TopDev, CareerViet,
  Glints, JobsGO, 123job, Workable). Công cụ đọc web chỉ trả bản tóm ý (không chép nguyên văn vì
  bản quyền) và 5/10 trang chặn truy cập (403/404, trang > 10 MB). Văn bản thử được dựng lại theo
  **đúng tiêu đề mục, ngôn ngữ, gạch đầu dòng và kỹ năng** của từng tin; 5 tin bị chặn dựng từ
  đoạn tóm tắt trong kết quả tìm kiếm. Lưu ở `data/eval/jd_external/` (không lên git).
- **CV:** 10 CV của nhóm (`data/cv_real`, cvr01–cvr10), ghép theo vai trò; thêm 3 ca lệch vai trò
  (CV bảo mật × JD DevOps, CV BA × JD Mobile, CV Mobile × JD kế toán) để kiểm điểm phải thấp.
- **Đường chạy:** giống `POST /match/single-jd` khi dán / tải file: kho tin thật 1.586 tin,
  vector Workers AI, Tầng 3 Gemini, bảng kỹ năng 3 nhóm. Ca 06 dán nguyên khối HTML + emoji, ca 07
  đi đường tải file PDF.

## 2. Ghi chú 10 trường hợp (sau khi sửa)

| Ca | Nguồn · JD | CV | Thử | Bắt buộc / ưu tiên | Số năm · cấp | Điểm | Nhận xét |
|---|---|---|---|---|---|---|---|
| 01 | TopDev · Backend Java/Spring | Backend | Tiếng Anh, hợp vai trò | 10 / 5 | 3 · middle | **85,7** | Đúng. Ưu tiên bắt được Tiếng Hàn, OCI (→ Cloud), Microservices |
| 02 | TopDev · Mid/Senior Frontend React | Frontend | "Required / Desirable Qualifications", gạch • | 14 / 0 | 5 · senior | **82,6** | Tách mục đúng sau sửa. Ưu tiên 0 vì **React Query, Storybook chưa có trong từ điển**. "Solid understanding" bị gắn **SOLID** (lỗi, chưa sửa) |
| 03 | CareerViet · DevOps | DevOps | Khoảng "5 – 8 năm" | 12 / 1 | 5 · senior | **94,5** | Đúng; không thiếu kỹ năng bắt buộc nào |
| 04 | Glints · Data Engineer | Data | Đoạn giới thiệu trước gạch đầu dòng | 10 / 3 | 2 · junior | **85,7** | Đúng; "2–3 năm" → 2 |
| 05 | JobsGO · AI Engineer (LLM) | AI/ML | Kỹ năng mới RAG, LangChain, vector DB | 12 / 4 | 2 · junior | **87,1** | Đúng; LangChain, LlamaIndex, Vector Database đều có trong từ điển |
| 06 | 123job · Automation Tester | QA | **Dán HTML + emoji** | 15 / 5 | 3 · middle | **82,0** | **Lỗi đã sửa**: trước sửa chỉ 1 kỹ năng bắt buộc (tiêu đề "⭐ KEY REQUIREMENTS ⭐" không nhận ra) |
| 07 | JobsGO · Middle Backend Java | Fullstack | **Tải file PDF** | 10 / 3 | 2 · middle | **71,9** | Đúng; CV Fullstack thiếu Java, Spring Boot, Kafka → điểm trung bình hợp lý |
| 08 | Workable · DevOps (AWS) | Bảo mật | Tiếng Anh, hợp một phần | 7 / 3 | 4 · middle | **73,9** | Hợp lý; công cụ ở mục Responsibilities (Terraform, Prometheus…) là "chỉ nhắc" theo thiết kế |
| 09 | Glints · Mobile Flutter | BA/PO | **Lệch vai trò** | 14 / 2 | 2 · — | **32,3** | **Lỗi đã sửa**: trước sửa 2 kỹ năng bắt buộc (tiêu đề "Job Requirement") và không có số năm ("2 years as a mobile developer"). Điểm thấp đúng |
| 10 | JobsGO · Kế toán tổng hợp | Mobile | **Không phải IT** | 2 / 0 | 3 · middle | **10,3** | Tầng 3 chạy, chỉ thêm 2 kỹ năng mềm → cảnh báo `few_skills`; MISA chưa có trong từ điển. Điểm rất thấp đúng |

Mọi lượt: tách mục bằng tiêu đề (`heading`), thời gian 0,2–1,8 giây (lượt có gọi Gemini lâu nhất).

## 3. Lỗi tìm thấy

| # | Lỗi | Ca | Sửa |
|---|---|---|---|
| 1 | Tiêu đề mục có emoji / ký hiệu hai đầu ("⭐ KEY REQUIREMENTS ⭐", "🔥 JOB DESCRIPTION 🔥") không được nhận là tiêu đề → kỹ năng bắt buộc rơi vào Mô tả | 06 | ✅ `skillkit/sections.py`: bỏ ký hiệu cuối tiêu đề trước khi so; thêm "key requirements" |
| 2 | Thiếu cách viết tiêu đề "Job Requirement" (số ít), "Desirable Qualifications", "Your skills & qualifications" | 02, 09, 01 | ✅ `config/jd_headings.yaml` (không đổi `model_version`, không gắn lại kỹ năng toàn kho) |
| 3 | "At least 2 years as a mobile developer", "3+ năm ở vị trí tương đương" không ra số năm (không có chữ "kinh nghiệm / experience") | 09 | ✅ thêm mẫu "N năm/years as / ở vị trí"; test chặn bắt nhầm "2 năm làm việc tại Hà Nội" |
| 4 | "**Solid** understanding of …" bị gắn kỹ năng **SOLID** (nguyên lý thiết kế) | 02 | ⏸ Cần sửa `config/skills.yaml` (chỉ nhận chữ hoa "SOLID" + ngữ cảnh) → đổi `model_version`, lượt crawl sau gắn lại kỹ năng toàn kho. **Chờ Duy duyệt** |

**Thiếu trong từ điển (ghi nhận, chưa thêm):** React Query, Storybook, MISA, Riverpod/Provider.
**Hạn chế đã biết:** dòng "Junior/Middle level" trong JD chưa dùng để suy cấp bậc khi chấm (chỉ
`/jd/parse` đọc dòng "Cấp bậc/Level:"); tiêu đề "Why <tên công ty>?" chưa nhận là Quyền lợi (nội
dung không có kỹ năng nên không ảnh hưởng điểm).

## 4. Kiểm thử

- `tests/unit/test_external_jd.py` (8 test): tiêu đề bọc emoji từ HTML, "Job Requirement" /
  "Desirable Qualifications", 5 mẫu số năm (gồm 2 mẫu không được bắt), dòng nội dung có ✅ cuối
  vẫn không thành tiêu đề.
- Toàn bộ: 1.072 passed.

## 5. Đề xuất

- Nhóm dán thêm 2–3 JD thật qua giao diện web (Render) để thử đúng thao tác copy của người dùng.
- Duyệt lỗi #4 (SOLID) và bổ sung 4 kỹ năng còn thiếu trong cùng một lần đổi từ điển.
