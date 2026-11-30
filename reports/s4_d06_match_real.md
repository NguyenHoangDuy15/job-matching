# S4-D06 · Top 10 trên 5 CV thật, so với đánh giá của chủ CV

Ngày 30/11/2026 · Duy · Issue S4-D06 (US-16 #408) · Script: `scripts/eval_match_real.py`

> **Trạng thái:** đã chạy Top 10 cho 5 CV thật (kho 1.624 tin, đúng đường `/match/jobs`, chỉ đọc),
> đã chấm 50 tin, đã sửa lỗi X lệch cấp (ranker-v1.1, mục 5).
>
> **Người chấm:** Duy, người soạn 5 CV này, nên chấm thay chủ CV. Duy cũng làm hệ thống nên điểm có
> thể thiên vị. Nên nhờ một người ngoài chấm lại trước khi dùng số này làm kết quả chính thức.

## 1. 5 CV (mã S3-D06, bạn bè đã đồng ý)

| Mã | Nghề | Kỹ năng máy đọc | Ứng viên sau lọc |
|---|---|---|---|
| cvr01 | Backend Java | 50 | 129 |
| cvr05 | DevOps / Cloud | 33 | 137 |
| cvr06 | Data Engineer | 29 | 135 |
| cvr08 | QA / Automation Test | 29 | 143 |
| cvr10 | IT Business Analyst / Product Owner | 28 | 143 |

5 nghề khác nhau để thử cả ba thành phần K (từ khóa), M (kỹ năng) và E (ngữ nghĩa).

## 2. Rà sơ bộ trước khi chủ CV chấm (Duy, chưa phải đánh giá của chủ CV)

- Đúng nghề: 47/50 tin trong 5 Top 10 cùng nghề với CV.
- Ngoài nghề: cvr05 hạng 8 "Software Engineer Backend" (DevOps → Backend); cvr06 hạng 7 "Senior
  Data Analyst" (cùng mảng dữ liệu, khác vai trò) và hạng 10 "Chief Technology Officer & CIO"
  (Data Engineer khoảng 4,5 năm → C-level).
- **Lệch cấp không bị trừ điểm:** nhiều tin Lead / Trưởng nhóm có X = 1,00 vì tin chỉ ghi số năm tối
  thiểu thấp (vd 3 năm). X chỉ so số năm, chưa dùng cột `seniority` của tin (lead, manager…). Ứng
  viên cần chủ CV xác nhận: nếu chủ CV chấm thấp các tin Lead thì đây là lỗi cần sửa ở X.
- cvr08 (Automation) nhận 4 tin "Manual Tester Lead" trong Top 5: cùng nghề kiểm thử nhưng khác
  hướng (manual / automation) và lệch cấp.
- cvr01 có 50 kỹ năng: CV liệt kê dài; M vẫn 0,62–0,81 nên không bị pha loãng.

## 3. Kết quả chấm (ranker-v1, đúng 50 tin trong phiếu)

`uv run python scripts/eval_match_real.py score` → `reports/eval_match_real.json`. Thang: 2 phù hợp,
sẽ ứng tuyển · 1 tạm được · 0 không phù hợp. P@k tính tin ≥ 1. Không trừ điểm vì nơi làm: lượt chạy
không lọc tỉnh, người dùng tự lọc trên web.

| CV | P@5 | P@10 | Số tin 2 / 10 | nDCG@10 | Top 1 = 2 |
|---|---|---|---|---|---|
| cvr01 Backend Java | 1,00 | 1,00 | 7 | 0,90 | không (Trưởng nhóm) |
| cvr05 DevOps | 1,00 | 0,90 | 5 | 0,85 | không (thiếu Azure) |
| cvr06 Data Engineer | 1,00 | 0,80 | 5 | 0,88 | không (tin sơ sài) |
| cvr08 QA Automation | 0,40 | 0,70 | 4 | 0,69 | không (tin chung chung) |
| cvr10 BA / PO | 1,00 | 1,00 | 5 | 0,93 | có |
| **Trung bình** | **0,88** | **0,88** | 26/50 | **0,85** | **1/5** |

- 6 tin bị chấm 0: 3 "Manual Tester Lead" cho cvr08 (sai hướng manual và sai cấp), "Software Engineer
  Backend" (Go) cho cvr05, "Senior Data Analyst" và "CTO & CIO" cho cvr06.
- 14 tin Lead / Trưởng nhóm / Architect / Manager: không tin nào được 2 (10 tin 1, 4 tin 0).
  Đây là lỗi lệch cấp đã nghi ở mục 2, sửa ở mục 5.

## 4. Ghi chú 5 trường hợp

1. **cvr01 Backend Java:** tốt nhất bộ. 10/10 cùng nghề và cùng stack. Hạng 1 lại là tin "Trưởng nhóm
   Java" (ghi 4 năm, X 0,97). Hạng 4 cần Go và Node.js bắt buộc, vẫn lên Top 5 nhờ K 1,00 (tiêu đề có
   "Java"), M chỉ 0,67.
2. **cvr05 DevOps:** đúng nghề trừ hạng 8 "Software Engineer Backend" (Go tooling). Tin này lên vì JD
   nhắc Kubernetes, Terraform, Google Cloud. Hạng 1 cần Azure (CV không có), M 0,78 vẫn đứng đầu. Có 2
   tin Lead. Tin VIB "Cloud Operations" là việc vận hành cấp junior.
3. **cvr06 Data Engineer:** hạng 1 (97,8) là tin chỉ có 2 kỹ năng, không ghi số năm nên M = 1,00 và X
   bị bỏ. **Tin sơ sài được điểm cao nhất.** Hạng 7 "Senior Data Analyst" (làm dashboard) sai vai trò.
   Hạng 10 CTO & CIO: tin ghi 4 năm nên X = 1,00.
4. **cvr08 QA Automation:** yếu nhất (P@5 0,40). Hạng 2–4 là cùng một tin "Manual Tester Lead" của
   Alphaway, đăng 3 lần (2 tên công ty khác nhau, nội dung gần như trùng). Hạng 7–8 cũng là 1 tin HD
   Securities đăng 2 lần. Hạng 1 lại là tin sơ sài (2 kỹ năng, M = 1,00) như cvr06.
5. **cvr10 BA / PO:** 10/10 đúng nghề, hạng 1 phù hợp. Điểm 1 do lệch cấp (3 tin Lead / Trưởng nhóm),
   1 tin PO mảng Design System, 1 tin không có mô tả.

**Lỗi chung, theo thứ tự ảnh hưởng:**

| # | Lỗi | Thấy ở | Xử lý |
|---|---|---|---|
| 1 | X chỉ so số năm, tin Lead / Manager ghi 3–4 năm nên CV 4 năm vẫn X = 1 | cả 5 CV | **Sửa ở PR này** (mục 5) |
| 2 | Tin trùng nội dung, khác công ty / mã tin, chưa gộp (`duplicate_of` trống) | cvr08 (5/10 tin) | Việc sau: gộp trùng khi crawl hoặc gộp tin gần trùng trong Top N |
| 3 | Tin ít kỹ năng (2–3) được M = 1,00 và nhảy lên hạng 1 | cvr06, cvr08, cvr10 | Việc sau: giảm M khi tin có ít kỹ năng, cần đo trên tập lớn hơn |
| 4 | Suy cấp bậc từ tiêu đề bỏ sót "(Lead)", "(Leader)" | cvr05 hạng 4, cvr06 hạng 9 | Việc sau: thêm mẫu vào `config/seniority.yaml` |

## 5. Sửa lỗi 1: X tính cả cấp bậc (ranker-v1.1)

- Năm yêu cầu của X = max(số năm tin ghi, mức sàn theo `core.jobs.seniority`): **lead 6 năm, manager 8
  năm**. Cấp khác giữ nguyên. Cấu hình ở `config/ranker_config.yaml` (`experience.seniority_min_years`).
  Tin Lead không ghi số năm giờ vẫn có X theo mức sàn. Giải thích trên thẻ ghi "yêu cầu 6 năm cấp lead".
- Chạy lại 5 CV (`data/eval/match_real/v1_1/`). Tin mới vào Top 10 (3 tin, đều cùng nghề, đúng cấp)
  được Duy chấm thêm cùng thang:

| | P@5 | P@10 | nDCG@10 | Top 1 = 2 |
|---|---|---|---|---|
| ranker-v1 | 0,88 | 0,88 | 0,85 | 1/5 |
| **ranker-v1.1** | **0,92** | **0,90** | **0,90** | **2/5** |

- cvr01: "Trưởng nhóm Java" từ hạng 1 xuống 3, "Java Developer Leader" ra khỏi Top 10. cvr06: CTO ra
  khỏi Top 10, Data Architect từ 3 xuống 6. cvr08: P@5 0,40 → 0,60, nDCG 0,69 → 0,82.
- Còn lại: X chỉ nặng 0,10 nên tin Lead chỉ mất khoảng 3 điểm H, vẫn ở Top 10 khi K, M, E cao. Lỗi 2
  và 3 chưa sửa. cvr08 vẫn còn 3 tin Manual Lead.
