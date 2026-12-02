# S7-D01 · Giải thích có kiểm duyệt: 0 kỹ năng bịa trên 30 mẫu

Đo 2026-12-02 21:12 · ranker ranker-v1.2 · model `gemini-3.5-flash-lite` · prompt `explain-v4` · lệnh `scripts/eval_explain.py tables | run | control | report`.

## Kết quả

| Chỉ số | Giá trị |
|---|---|
| **Kỹ năng bịa trong câu hiện cho người dùng (AC)** | **0 / 30 mẫu** |
| Mẫu đối chứng bị sửa có chủ ý, Guard bắt được | 90 / 90 |
| LLM đạt ngay lượt đầu | 27 / 30 |
| LLM lượt đầu có kỹ năng bịa (Guard chặn) | 0 / 30 mẫu |
| Nguồn câu cuối: LLM / câu mẫu | 29 / 1 |
| Đạt sau lượt gọi lại | 2 |
| Thời gian lần đầu p50 / p95 / max | 1219 / 2692 / 2854 ms (vượt 4 giây: 0) |
| Token vào / ra (lượt 1) | 53.947 / 8.071 |
| Chi phí ước tính nếu trả phí (lượt 1) | 0.0364 USD |
| Chạy lại lượt 2: trúng cache | 29 / 30 (max 1 ms) · gọi mới 2 (câu mẫu không vào cache nên lần sau gọi lại) |

## Các vòng chỉnh prompt (cùng 30 mẫu, Guard bản cuối không đổi luật bịa)

| Prompt | Câu LLM / câu mẫu | Đạt ngay lượt đầu | Bịa ở lượt đầu (bị chặn) | Bịa trong câu hiện | p95 ms |
|---|---|---|---|---|---|
| `explain-v1` | 28 / 2 | 26 / 28 | 0 | 0 | 3094 |
| `explain-v2` | 23 / 7 | 15 / 28 | 0 | 0 | 3366 |
| `explain-v3` | 25 / 5 | 20 / 29 | 0 | 0 | 2846 |
| `explain-v4` | 29 / 1 | 27 / 30 | 0 | 0 | 2692 |

- `explain-v1`: đủ 30 câu dùng được nhưng 28/30 liệt kê 5–14 kỹ năng một câu, viết 4.4 thay vì 4,4, in mã slug (ci_cd, typescript) ở 1 câu; 2 lượt Gemini lỗi 503 → câu mẫu.
- `explain-v2`: thêm luật ≤ 4 kỹ năng mỗi phần, tên đúng 'ten', đúng mức bắt buộc/ưu tiên; sửa hình thức trước Guard (slug → tên, 4.5 → 4,5); gọi lại khi 503. LLM vẫn liệt kê dài → 8/30 câu mẫu.
- `explain-v3`: chỉ gửi mỗi nhóm ≤ 3 kỹ năng (bắt buộc trước, rồi % thị trường) → 6/30 câu mẫu; còn lại improve gộp chưa rõ + thiếu = 5–6 tên; 1 câu dùng thuật ngữ nội bộ 'nhóm chưa rõ'.
- `explain-v4`: có bằng chứng 3 / chưa rõ 2 / thiếu 2, cấm 'nhóm chưa rõ' → 29/30 câu LLM, 0 bịa; thêm luật kiểm câu đủ/chưa đủ số năm (v1 có 1 câu nói CV 5,4 năm 'đáp ứng tốt yêu cầu' khi tin cần 6 năm; v3–v4: 0).

## Mẫu

- 30 cặp CV–JD từ pool nhãn EN-04, 20 CV, bậc điểm thấp 10, giữa 10, cao 10.
- Nhóm nghề CV: backend 7, data_ai 5, devops 2, frontend 3, fullstack 2, mobile 1, other 9, qa 1.
- Kỹ năng trong bảng: trung vị 14.5, ít nhất 1, nhiều nhất 20; tổng 398 dòng: có bằng chứng 134, chưa rõ 98, CV chưa thể hiện 166.
- Gửi LLM sau khi cắt (có bằng chứng ≤ 3, chưa rõ ≤ 2, thiếu ≤ 2): trung vị 6.5 kỹ năng / bảng.

## Vi phạm LLM gây ra (mọi lượt gọi, trước khi hiện)

| Mã | Số lần | Nghĩa |
|---|---|---|
| `too_many_skills` | 4 | một phần nhắc quá 4 kỹ năng (khó đọc) |

## Mẫu đối chứng (Guard có bắt được bịa không)

| Kiểu sửa | Bắt được |
|---|---|
| chèn kỹ năng ngoài bảng vào chữ | 30 / 30 |
| khai sai claim | 30 / 30 |
| nhắc kỹ năng thiếu như điểm hợp | 28 / 28 |
| khai skill_id ngoài bảng | 2 / 2 |

## Đọc tay 30 câu

- Đọc cả 30 câu bản explain-v4: 0 kỹ năng ngoài bảng, 0 câu nói CV có kỹ năng mà CV chưa thể hiện, 0 câu sai chiều số năm (2 CV ít năm hơn tin: câu viết trung tính 'so với mức 6 năm').
- Đúng nhóm: kỹ năng chỉ liệt kê luôn được khuyên 'ghi rõ vào Kinh nghiệm/Dự án'; kỹ năng thiếu luôn viết 'CV chưa thể hiện', không câu nào nói 'không biết'.
- Lỗi diễn đạt Guard không bắt (ghi cho S7-D06): s01-1954 'bạn cũng khớp qua Java' (đúng ra Java được tính qua Spring Boot — đảo chiều 'khớp qua'); 2 câu dùng cụm gượng 'cho vị trí bắt buộc'; 4 câu nhắc 'điểm phù hợp 9x' thừa vì thẻ đã hiện điểm.
- Câu mẫu (1/30, s01-1877: LLM 2 lượt đều liệt kê 7 kỹ năng) đọc được, đúng bảng, nhưng khô hơn câu LLM.
- Điểm H của 30 cặp đều 89–100: pool EN-04 lấy Top 10 mỗi CV nên bậc 'thấp' vẫn là tin khá hợp; giải thích cho tin điểm thấp hẳn chưa được thử (S7-D06 đọc 20 giải thích thật).

## Ví dụ (CV giả lập, không phải CV thật)

- **thấp · devops** (llm): Bạn có 7,9 năm kinh nghiệm, vượt mức 3 năm tin yêu cầu, và CV có bằng chứng về Monitoring & Observability, DevOps, AWS là các kỹ năng bắt buộc. *Cloud Computing và Linux mới chỉ được liệt kê nên cần ghi rõ vào Kinh nghiệm; Information Security và Docker là kỹ năng bắt buộc mà CV chưa thể hiện.*
- **thấp · backend** (llm): Bạn có điểm phù hợp 97, và CV có bằng chứng dùng REST API, Git trong kinh nghiệm hoặc dự án, đúng kỹ năng bắt buộc; bạn cũng khớp qua Java cho vị trí bắt buộc này. *HTML, Spring chỉ mới được liệt kê nên cần ghi rõ vào Kinh nghiệm hoặc Dự án; API và React là các kỹ năng bắt buộc mà CV chưa thể hiện.*
- **thấp · other** (llm): Bạn có 4,6 năm kinh nghiệm, đáp ứng mức 1 năm tin yêu cầu, và CV có bằng chứng về Phần cứng máy tính trong kinh nghiệm/dự án, đúng kỹ năng bắt buộc của vị trí. *Tiếng Anh là kỹ năng ưu tiên mà CV chưa thể hiện.*

## Giới hạn

- Lớp dò trên chữ dựa vào từ điển 381 kỹ năng: kỹ năng ngoài từ điển chỉ bị CẢNH BÁO (`unknown_term`) để đọc tay, không tự chặn. Lượt này: 0 cảnh báo.
- Guard kiểm kỹ năng và con số, không kiểm được câu chữ diễn giải sai (đọc tay bù).
- Không gửi đoạn trích CV cho Gemini (gói miễn phí được dùng dữ liệu gửi lên): câu giải thích nói theo nhóm bằng chứng, đoạn trích CV hiện ở bảng kỹ năng cạnh bên.
