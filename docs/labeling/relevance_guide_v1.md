# Hướng dẫn gán nhãn CV–JD v1 (1 trang)

EN-04 · S4-D08 · Chốt từ bản v0 của Thịnh (`relevance_guide_v0.md`, có ví dụ đầy đủ) · 30/11/2026

**Câu hỏi cho mỗi cặp:** nếu hệ thống gợi ý tin này cho người có CV này, gợi ý đó tốt đến mức nào?
Nhãn dùng để tính nDCG@10 (gain `2^nhãn − 1`: 0, 1, 3, 7), nên **chặt tay với nhãn 3**.

| Nhãn | Nghĩa | Khi nào |
|---|---|---|
| **3** Rất phù hợp | Nộp ngay | Đúng nghề, đúng cấp, có gần hết yêu cầu bắt buộc (thiếu tối đa 1 must phụ) |
| **2** Phù hợp | Đáng nộp | Đúng nghề, thiếu 1–2 must, hoặc lệch 1 bậc cấp, hoặc chỉ có kỹ năng tương đương cho must cốt lõi |
| **1** Liên quan một phần | Chỉ nộp nếu muốn chuyển hướng | Cùng lĩnh vực nhưng khác vai trò, hoặc lệch cấp ≥ 2 bậc, hoặc thiếu phần lớn must |
| **0** Không liên quan | Không nộp | Khác nghề; chỉ trùng từ khóa bề mặt |

**Chấm theo 3 câu, lấy mức thấp nhất:**
1. **Cùng nghề?** Theo việc thật sự làm, không theo từ khóa. Khác nghề → 0. Cùng lĩnh vực, khác vai trò (QA ↔ BA, Data Analyst ↔ Data Engineer) → 1.
2. **Cùng cấp?** Intern/Fresher (< 1 năm) · Junior (1–2) · Mid (2–5) · Senior (≥ 5) · Lead/Manager. Lệch ≥ 2 bậc (thiếu **hoặc thừa**) → tối đa 1. Lệch 1 bậc → tối đa 2. JD "không yêu cầu kinh nghiệm" khớp Intern, Fresher, Junior.
3. **Đủ must?** Gần đủ → 3 · thiếu 1–2 → 2 · thiếu phần lớn → 1. Yêu cầu ưu tiên chỉ để chọn giữa hai mức, không vượt giới hạn của câu 1–2.

**Must phụ** (chốt câu hỏi mở 3): must **không** nằm trong tiêu đề tin và không thuộc 3 must đầu của mục Yêu cầu. Thiếu một must chính → tối đa 2.

**Quy tắc ca khó**
- Phân vân giữa hai mức → chọn **thấp hơn**, ghi `phân vân` vào ghi chú.
- Java ≠ JavaScript, Data Entry ≠ Data Analyst, QA/QC sản xuất ≠ QA phần mềm.
- Kỹ năng tương đương (React ↔ Vue, MySQL ↔ PostgreSQL, AWS ↔ GCP) tính một nửa; thay cho must cốt lõi → tối đa 2.
- Kỹ năng chỉ có trong mục Kỹ năng, không có ở kinh nghiệm/dự án: vẫn tính có, nhưng là bằng chứng yếu khi phân vân.
- Chuyển ngành (dự án/khóa học đúng nghề, đi làm nghề khác): JD Fresher/Junior → tối đa 2; JD Mid trở lên → tối đa 1.
- Tin tuyển nhiều vị trí: chấm theo vị trí hợp CV nhất. Hai tin giống hệt nội dung → cùng nhãn.
- **Không xét** lương, địa điểm (chốt câu hỏi mở 1), tên, giới tính, tuổi, ảnh, quê quán. JD đòi giới/tuổi: bỏ qua yêu cầu đó.
- Tin chỉ có tiêu đề không có trong pool (chốt câu hỏi mở 4: bỏ thay vì giới hạn ở 2).
- Chỉ đọc văn bản CV và JD trên trang. Trang **không** hiện điểm, thứ hạng hay hệ thống nào gợi ý.

**Cách làm trên trang gán nhãn** (`label_<tên>.html`, mở bằng trình duyệt, không cần mạng): đọc CV
bên trái, JD bên phải, bấm phím **0–3** (tự sang cặp sau), ← → để quay lại. Tiến độ lưu trong
trình duyệt; **cuối mỗi buổi bấm "Tải JSONL"** và gửi file `labels_<tên>.jsonl` cho Duy (riêng, không
đưa vào nhóm chung hay git: trang chứa văn bản CV thật đã che PII).

**Hiệu chuẩn:** trước khi chấm, cả nhóm đọc 12 ví dụ ở mục 5 của bản v0 và thống nhất cách hiểu
(15 phút). Khoảng 10% cặp được giao ngẫu nhiên cho 2 người để đo kappa (mục tiêu ≥ 0,6); sau
khoảng 50 cặp mỗi người, Duy chạy `merge` và cả nhóm xem lại các cặp lệch nhau ≥ 2 nhãn.

**Bổ sung 04/12/2026: cách xác định cấp của tin** (chốt sau buổi kiểm S5-D08, theo cách chấm của
Claude; bảng 6 cặp ở `session_s5_d08.md`)

- Tiêu đề có **Lead / Leader / Trưởng nhóm / Manager / Quản lý** → tin cấp **Lead**, kể cả khi mục
  Yêu cầu chỉ đòi 2–3 năm. Ví dụ: CV Mid (khoảng 4 năm) vào "Pentest Engineer (Lead)" thì lệch 2
  bậc → tối đa 1.
- Tiêu đề ghi **hai cấp** (Lead/Senior, Middle/Senior) → lấy cấp **gần CV nhất**.
- Tin nhận **sinh viên, người sắp hoặc mới tốt nghiệp**, hoặc mô tả việc kiểu "học cách…, được đào
  tạo…" → tin cấp **Fresher**, kể cả khi ghi thêm "từ 1 năm". CV Mid trở lên vào tin này thì lệch
  ≥ 2 bậc → tối đa 1.
- Tiêu đề không ghi cấp → xác định cấp theo số năm ở mục Yêu cầu.
