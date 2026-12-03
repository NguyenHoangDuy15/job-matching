# S7-D06 — Đọc 20 giải thích thật, chỉnh prompt (#585)

**Kết quả:** prompt `explain-v5` → `explain-v7`. Trên 20 giải thích thật, các lỗi đọc thấy giảm từ 18 lần (v5) về 0 lần cho 6 loại lỗi đã sửa; vẫn 0 kỹ năng bịa; 20/20 do LLM viết (v6 phải rơi về mẫu cứng 5/14 lượt người tìm việc). Hồi quy 30 mẫu của S7-D01 không xấu đi: 0 kỹ năng bịa cho cả 2 người đọc, p95 1,5 s (v5: 2,7 s / 3,3 s), Guard vẫn bắt 90/90 câu sửa có chủ ý.

## 1. Dữ liệu đọc

| Nhóm | Số mẫu | Nguồn | Ghi chú |
|---|---|---|---|
| Người tìm việc | 14 | Top N thật trên production (`app.match_requests`), 4 người dùng, ẩn danh u0–u3 | Chọn rải theo điểm 4,6 → 89,8 để có cả tin hợp thấp và cao |
| Nhà tuyển dụng | 6 | CV EN-04 nguồn `r` (đã đồng ý dùng) ghép với tin thật | Điểm 95–100 |

`scripts/eval_explain.py real` lấy mẫu, `real-run` sinh giải thích, kết quả ở `data/eval/explain/real20_<phiên bản>.json` (gitignored). Bảng bằng chứng gửi cho LLM chỉ có tên kỹ năng, nhóm, số năm — không có đoạn trích CV, tên hay liên hệ.

## 2. Ghi chú lỗi đã sửa

| # | Lỗi | v5 | v6 | v7 | Ví dụ (v5 → v7) | Nguyên nhân | Cách sửa |
|---|---|---|---|---|---|---|---|
| 1 | Khuyên "bổ sung vào CV" kỹ năng chưa có, không điều kiện | 5 | 0 | 0 | u1-q23: "Bạn nên bổ sung kỹ năng Thích nghi và Giao tiếp vào CV." → "…là các kỹ năng bắt buộc mà CV chưa thể hiện, hãy bổ sung vào CV **nếu bạn đã dùng thật**." | Prompt chỉ nói "gợi ý bổ sung" — dễ thành xúi khai khống | Luật prompt + Guard `unconditional_add` (người tìm việc: kỹ năng thiếu + "bổ sung/thêm" mà không có "nếu" → vi phạm) |
| 2 | Kỹ năng "khớp qua" kỹ năng khác bị khuyên "ghi rõ" như thể đã có | 3 | 0 | 0 | u1-q20: "Bạn nên ghi rõ Hibernate và JPA vào phần Kinh nghiệm" → "Hibernate và JPA được tính một phần nhờ Java." | Bảng có cột `khop_qua` nhưng prompt không nói nghĩa | Giải nghĩa `khop_qua` trong prompt; Guard `via_as_owned` |
| 3 | Nhắc điểm số ("65 điểm phù hợp") | 6 | 0 | 0 | u1-q20: "Bạn đạt 65 điểm phù hợp…" → không nhắc điểm | Bảng gửi `diem_phu_hop`, LLM đọc lại nguyên con số — người dùng đã thấy điểm trên thẻ | Gửi `muc_do_phu_hop` (thấp / trung bình / cao) thay cho điểm; cấm "điểm phù hợp", "điểm tương thích" |
| 4 | Biệt ngữ "chưa rõ" (tên nhóm nội bộ) | 2 | 0 | 0 | "Docker chưa rõ" | Tên nhóm `weak` dịch là "chưa rõ" | Đổi tên nhóm thành "chưa thể hiện rõ"; cấm "chưa rõ" |
| 5 | "cho vị trí bắt buộc" (câu sai ngữ pháp) | 1 | 0 | 0 | — | LLM ghép "bắt buộc" vào sai chỗ | Cấm cụm "vị trí bắt buộc" |
| 6 | Lời khuyên chung chung khi không thiếu gì | 1 | 0 | 0 | u0-q46: "Bạn nên kiểm tra lại để bổ sung thêm các kỹ năng khác nếu có." → "Hãy ghi thêm các kết quả cụ thể với con số hoặc quy mô cho Phân tích dữ liệu…" | Không có luật cho trường hợp đủ kỹ năng | Luật "không thiếu gì → khuyên ghi kết quả cụ thể"; cấm "kiểm tra lại" |
| 7 | Kỹ năng thiếu bị nói là "mới chỉ được liệt kê" | — | — | 1 → 0 | u0-q9: "API mới chỉ được liệt kê" → "API và Trí tuệ nhân tạo là kỹ năng bắt buộc mà CV chưa thể hiện…" | LLM nhầm nhóm `thieu` với nhóm "chưa thể hiện rõ" | Guard `missing_as_listed` (vế câu có "liệt kê" + kỹ năng nhóm thiếu → viết lại) |
| — | Kỹ năng bịa | 0 | 0 | 0 | | | Guard S7-D01 giữ nguyên |
| **Σ** | | **18** | **0** | **0** | | | |

### Vì sao có v6 rồi mới tới v7

v6 sửa hết 6 lỗi nhưng 5/14 giải thích người tìm việc bị Guard chặn cả 2 lượt và rơi về mẫu cứng. Hai luật mới đá nhau với luật cũ:

| Xung đột ở v6 | Sửa ở v7 |
|---|---|
| "Mức thấp thì giải thích vì sao bằng kỹ năng" ↔ Guard `missing_in_fit` (không được nhắc kỹ năng thiếu ở phần "hợp") | Phần "hợp" chỉ nói mức thấp, không gọi tên kỹ năng thiếu; tên kỹ năng thiếu để ở phần "cải thiện" |
| "Không thiếu gì thì khuyên ghi kết quả" ↔ Guard `strong_in_improve` (không nhắc kỹ năng mạnh ở phần "cải thiện") | Guard cho phép kỹ năng mạnh ở "cải thiện" khi câu nói về kết quả/con số/số liệu/quy mô/thành tích, hoặc kỹ năng đó là `khop_qua` |

Mẫu cứng (template) cũng được sửa cho cùng giọng: "CV có liên quan tới X (tính qua Y)…", "Nếu đã dùng X, nên ghi rõ việc đó vào mục Kinh nghiệm hoặc Dự án."

## 3. Hồi quy (30 mẫu S7-D01 + 90 câu sửa có chủ ý)

| Chỉ số | v5 người tìm việc | v7 người tìm việc | v5 HR | v7 HR |
|---|---|---|---|---|
| Kỹ năng bịa sau Guard | 0 | 0 | 0 | 0 |
| LLM viết / mẫu cứng | 28 / 2 | 30 / 0 | 26 / 4 | 29 / 1 ¹ |
| Phải thử lại lượt 2 | 4 | 2 | 9 | 2 |
| p50 / p95 (ms) | 1350 / 2700 | 1212 / 1508 | 1481 / 3340 | 1081 / 1513 |
| Chi phí 30 mẫu (USD) | 0,036 | 0,038 | 0,043 | 0,029 |

¹ 6 mẫu HR lấy từ cache (cùng bảng với lượt trước), tính là LLM.

Kiểm soát: Guard bắt **90/90** câu bị sửa có chủ ý (chèn kỹ năng ngoài bảng 30, khai sai claim 30, nhắc kỹ năng thiếu như điểm hợp 28, `skill_id` ngoài bảng 2).

Prompt v7 dài hơn (~1.940 token vào/lượt so với ~1.640) nhưng ít phải thử lại hơn, nên tổng chi phí gần như không đổi.

## 4. Còn lại

- **Nói quá ở phần "hợp"** (2/20): u3-q27 "đáp ứng đúng yêu cầu của vị trí" dù còn thiếu Active Directory; u1-q20 "đúng các kỹ năng bắt buộc của vị trí" dù còn thiếu Code Review, Git. Không bịa kỹ năng nhưng làm người đọc tưởng đã đủ. Chưa chặn bằng Guard vì cụm từ rất đa dạng; đề xuất thêm vào luật cấm ở lần chỉnh sau nếu gặp lại trên dữ liệu "Giải thích này sai".
- 6 mẫu HR đều điểm cao (95–100) vì CV EN-04 khớp tốt; chưa đọc giải thích HR cho ứng viên điểm thấp.
- Cache theo `prompt_version`: đổi sang `explain-v7` làm toàn bộ giải thích đã lưu trong `app.explanations` hết hiệu lực, lượt xem đầu tiên sau khi deploy sẽ gọi lại LLM.

## 5. File thay đổi

- `src/explain/prompt.py` — luật v7 cho người tìm việc và HR, ví dụ mẫu.
- `src/explain/evidence.py` — `fit_level()`, gửi `muc_do_phu_hop` thay cho điểm, nhóm "chưa thể hiện rõ".
- `src/explain/guard.py` — `_advice_rules` (`missing_as_listed`, `unconditional_add`, `via_as_owned`), `_strong_ok_in_improve`.
- `src/explain/explainer.py` — câu mẫu cứng.
- `config/explain.yaml` — `prompt_version: explain-v7`, thêm cụm từ cấm.
- `scripts/eval_explain.py` — lệnh `real`, `real-run`.
- `tests/unit/test_explain.py`, `tests/unit/test_api_explain.py`.
