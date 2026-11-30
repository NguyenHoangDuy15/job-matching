# S4-D06 · Top 10 trên 5 CV thật, so với đánh giá của chủ CV

Ngày 30/11/2026 · Duy · Issue S4-D06 (US-16 #408) · Script: `scripts/eval_match_real.py`

> **Trạng thái:** đã chạy Top 10 cho 5 CV thật (kho 1.624 tin, đúng đường `/match/jobs`, chỉ đọc).
> **Chờ chủ CV chấm** (`danh_gia` 2/1/0 + lý do) để điền mục 3 và ghi chú 5 trường hợp.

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

## 3. Kết quả chủ CV chấm (điền sau)

`uv run python scripts/eval_match_real.py score` → P@5, P@10, nDCG@10, Top 1 phù hợp, lý do sai.

## 4. Ghi chú 5 trường hợp (điền sau khi có lý do của chủ CV)
