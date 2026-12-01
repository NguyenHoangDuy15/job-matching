# S5-D02 · Bảng kỹ năng 3 nhóm, đoạn trích JD/CV song song, % thị trường trong nhóm nghề

Ngày 30/11/2026 · Duy · Issue #518 (US-21 #414) · Kiểm: `scripts/check_gap.py`

> **Kết quả:** AC "JSON gap đúng trên 5 cặp kiểm tay" **đạt**: 5 cặp CV thật × tin thật / JD dán,
> 55 dòng kỹ năng, nhóm, đoạn trích, mục CV và % thị trường đúng ở mọi dòng (kiểm tự động 0 vấn đề,
> kiểm tay từng dòng). Để có "% trong nhóm nghề" đã làm thêm bộ phân loại nhóm nghề (trước đó 0/1.711
> tin có nhóm): 47/50 tiêu đề kiểm tay đúng (94%).

## 1. Vì sao phải làm thêm nhóm nghề

`mart.skill_weekly` tính % theo `core.jobs.job_family_id`, nhưng **không bước nào ghi cột này**:
cả 1.711 tin mở để trống, bảng chỉ có số của "mọi nhóm nghề". AC US-21 cần "% tin **trong nhóm
nghề** yêu cầu kỹ năng", nên làm bộ phân loại theo cùng kiểu `seniority.yaml`:

| Bước | Cách |
|---|---|
| Tiêu đề | `config/job_families.yaml`, xét QA → DevOps → Fullstack → Data & AI → Mobile → Frontend → Backend |
| Kỹ năng | Tiêu đề chung chung ("Developer", "Lập trình viên", "Technical Lead") → kỹ năng bắt buộc bỏ phiếu; hòa Frontend/Backend → Fullstack |
| Còn lại | 8 "Product / BA / Khác" |

Gắn khi crawl (theo tiêu đề) và sau bước gắn kỹ năng (theo kỹ năng, cũng lấp tin chưa có nhóm).
Đã chạy `rederive_jobs.py --field job_family --apply` trên Supabase (2.991 tin) và làm mới
`mart.skill_weekly` tuần 30/11.

| Nhóm | Tin mở | Ví dụ % (tuần 30/11) |
|---|---|---|
| Backend | 140 | Java 50,7% (mọi nhóm: 10,9%) |
| Frontend | 27 | React 66,7% (mọi nhóm: 5,0%) |
| Fullstack | 58 | |
| Mobile | 32 | |
| Data & AI | 101 | Python 79,2% (mọi nhóm: 18,7%) |
| DevOps & Cloud | 153 | |
| QA / Tester | 120 | |
| Product / BA / Khác | 1.080 | gồm thiết kế, kinh doanh, IT support, an toàn thông tin… |

Kiểm tay 50 tiêu đề ngẫu nhiên: 47 đúng. Sai: "Chuyên gia xây dựng mô hình phát hiện gian lận"
(nên Data & AI), "Nutanix Software Engineer" (mơ hồ), "Senior IT Infrastructure" (đã sửa luật).

## 2. Bảng kỹ năng (`ranking/gap.py`)

| Phần | Cách làm | Vì sao |
|---|---|---|
| 3 nhóm | `missing` không có kỹ năng / kỹ năng liên quan · `weak` chỉ liệt kê, tự thêm, hoặc chỉ khớp qua cha / anh em · `strong` có bằng chứng, khớp đúng hoặc qua kỹ năng con | Đúng định nghĩa wireframe S4-H08 |
| Thứ tự | thiếu → yếu → có bằng chứng; bắt buộc trước; rồi % thị trường giảm dần | AC "Kỹ năng bắt buộc còn thiếu xếp lên đầu" |
| Đoạn trích JD | Tin có sẵn: `core.job_skills.evidence` (đọc riêng cho tin đang chấm); JD dán: câu bộ gắn kỹ năng trả | Không nạp 31 nghìn câu vào RAM |
| Đoạn trích CV | `app.cv_skills.evidence` (đã che PII), qua `get_cv_for_match` (migration 0025); mục CV tìm từ `parsed_sections` | |
| Tô vàng | `highlight` theo tên + alias trong từ điển (dài nhất trước: "Java 17") | |
| % thị trường | Kho trong RAM nạp `mart.skill_weekly` tuần mới nhất qua `matcher_ro` (0025); nhóm < 20 tin hoặc JD dán không rõ nhóm → số của mọi nhóm nghề, `family_fallback = true` | Tránh % ảo từ vài tin |
| Câu chữ | Chỉ "CV chưa thể hiện"; test chặn "không biết" trong mọi câu API trả | AC US-21 |

## 3. Kiểm tay 5 cặp (`data/eval/gap_check/`, không lên git)

| Cặp | CV × JD | Ca kiểm | Thiếu / yếu / có |
|---|---|---|---|
| 1 | cvr01 Backend Java × Java Developer SpringBoot, Oracle, Kafka (Backend) | khớp qua kỹ năng liên quan (Git → GitHub, Integration Testing → Kiểm thử) | 4 / 4 / 9 |
| 2 | cvr05 DevOps × Cloud Operation / Platform Engineer (DevOps & Cloud) | chỉ liệt kê (GCP, IAM), qua kỹ năng con (Helm → Kubernetes) | 2 / 2 / 8 |
| 3 | cvr08 QA × QC / Tester, Jira, Postman (QA / Tester) | bắt buộc thiếu + kỹ năng tự thêm (Tư duy logic) | 1 / 3 / 4 |
| 4 | cvr10 BA / PO × Business Analyst Banking (Khác) | nhóm Khác, kỹ năng ưu tiên thiếu xếp sau bắt buộc thiếu | 2 / 0 / 7 |
| 5 | cvr06 Data Engineer × JD dán "Senior Data Engineer" | JD không có trên JobMatch, nhóm suy từ tiêu đề | 2 / 3 / 4 |

Kiểm tự động mỗi dòng (nhóm khớp mức bằng chứng, vùng tô vàng có chữ, câu trích nằm đúng mục CV,
% bằng `mart.skill_weekly`, bắt buộc thiếu đứng đầu): **0 vấn đề**. Kiểm tay từng dòng (Claude,
người làm hệ thống): logic bảng đúng mọi dòng. Duy hoặc một người khác nên xem lại phiếu
`gap_check.md` trước khi tính là nghiệm thu chính thức.

**Lỗi đầu vào thấy được (không phải lỗi bảng kỹ năng, ghi để sửa từ điển sau):**
- JD "GitHub Copilot" bị gắn GitHub; "Wireframe" bị gắn UI/UX Design (cặp 1, 4).
- CV tiếng Anh nhưng "Tiếng Anh" vào nhóm thiếu (cặp 4): CV không có câu nêu trình độ, đúng quy
  tắc gợi ý ngoại ngữ ở S3, nhưng nên hiện gợi ý "Bạn có biết …?" thay vì thiếu.
- CV "Optimized complex SQL queries" chưa được gắn Query Optimization (cặp 1).

## 4. Kiểm thử

- `tests/unit/test_gap.py` (14 test): thứ tự 3 nhóm; đoạn trích song song tô đúng tên kỹ năng, mục
  CV, khớp qua kỹ năng anh em lấy câu của kỹ năng CV; % trong nhóm, nhóm ít tin dùng số mọi nhóm,
  JD dán không rõ nhóm; việc nên làm; **không có chữ "không biết"**; luật nhóm; cắt đoạn trích.
- `tests/unit/test_job_family.py` (17 test): luật tiêu đề, tiêu đề chung chung theo kỹ năng, hòa.
- `db/tests/rls_test.sql` nhóm 9: `get_cv_for_match` có `evidence`; `matcher_ro` đọc được
  `mart.skill_weekly` nhưng vẫn không đọc `app.cv_skills`. Luồng CI local: 209/209 PASS.
- Toàn bộ: 1.029 passed.

## 5. Việc còn lại

- Tùng: chạy migration 0022 (S5-D01) và 0025 trên Supabase. Thiếu 0025 thì API vẫn chạy, `market_share` và `cv_snippet` là null.
- Thịnh (S5-H03): hiện `gap.items` theo `docs/api/match-single-jd.md`.
