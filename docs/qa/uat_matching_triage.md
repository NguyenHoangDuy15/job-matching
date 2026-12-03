# UAT: ghi lỗi và phân mức cho phần matching / giải thích AI

S8-D02 (#599), S8-D03 (#600) · dùng chung với S8-H02, S8-H03 (buổi UAT) và S8-H04 (tổng hợp lỗi).

## 1. Trong buổi UAT: người quan sát ghi gì

Mỗi lỗi phần matching ghi **4 thứ**, đủ để tìm lại đúng lượt chấm sau buổi:

| Ghi | Ví dụ | Vì sao |
|---|---|---|
| Mã người tham gia | P03 | Người điều phối giữ bảng P03 ↔ email, không đưa lên issue |
| Giờ (phút) | 09:42 | Tìm lượt chấm theo thời gian |
| Màn hình + thao tác | Việc phù hợp, N=10, lọc Hà Nội | Tái hiện bộ lọc |
| Hạng và tin bị sai, câu người dùng nói | Hạng 3 "Fullstack Developer", "CV tôi là Android mà" | Mô tả lỗi |

Chấm 1 JD có mã lượt chấm trên URL (`/cham-do-khop/<id>`), ghi luôn mã đó.

## 2. Sau buổi: tái hiện (người phụ trách matching)

```bash
uv run python scripts/uat_repro.py find --email <email> --since "2026-12-22 09:00"   # ra mã lượt chấm
uv run python scripts/uat_repro.py show <id> --rerun        # gói tái hiện + chấm lại bằng code hiện tại
uv run python scripts/uat_repro.py feedback --since "2026-12-22 09:00"   # lượt bấm "Giải thích này sai"
```

`show` ghi `data/uat/req_<id>.json` (đầy đủ, chỉ ở máy) và `req_<id>.md` (dán vào issue: không có
email, mã người dùng, văn bản CV hay góp ý tự do). `--rerun` chấm lại bằng code và kho tin hiện tại, đúng
đường API của loại lượt chấm, để biết lỗi còn không:

| Loại lượt | Chấm lại thế nào | Cho biết |
|---|---|---|
| Việc phù hợp (Top N) | cùng CV, bộ lọc, N | hạng mới của từng tin cũ, tin đã đóng, tin mới vào Top N |
| Chấm 1 JD | tin còn mở: như Top N; tin đã đóng / JD dán: gắn kỹ năng lại từ văn bản JD | điểm mới, kỹ năng JD thêm / mất so với lúc chấm |
| HR xếp hạng | đúng các CV của lượt gốc với JD HR đã lưu | hạng và điểm mới của từng ứng viên (nhãn ẩn danh `c-xxxxxx`) |

Tạo issue bằng mẫu **"UAT: lỗi matching / giải thích AI"** và dán đoạn `req_<id>.md` vào mục "Gói tái hiện".
Lỗi được coi là "có bước tái hiện" (điều kiện xong của S8-D02) khi issue có gói tái hiện **hoặc** ghi rõ
vì sao không tái hiện được (lượt chấm không lưu, tin đã xóa…).

## 3. Mức độ

| Mức | Định nghĩa cho phần matching / AI | Ví dụ | Xử lý |
|---|---|---|---|
| **Cao** | Sai làm người dùng mất tin vào kết quả, hoặc không dùng được chức năng | Giải thích nói CV có kỹ năng mà CV không có (bịa); tin khác hẳn nghề nằm Top 3; 5xx / 503 kéo dài > 1 phút; CV đọc ra 0 kỹ năng dù CV rõ ràng; điểm 100 cho tin không khớp kỹ năng nào | Sửa trong S8-D03 (22/12), phải về 0 |
| **Trung bình** | Kết quả dùng được nhưng có chỗ sai người dùng nhận ra | Bỏ sót 1–2 kỹ năng phổ biến khi đọc CV/JD; tin khác nghề ở hạng 4–10; giải thích nói quá ("đáp ứng đúng yêu cầu" khi còn thiếu); khoảng cách kỹ năng ghi thiếu kỹ năng hiển nhiên | S8-D04 (#605) |
| **Thấp** | Câu chữ, trình bày, gợi ý chưa hay | Câu giải thích lủng củng; tên kỹ năng tiếng Anh/Việt lẫn lộn; thứ tự hai tin gần điểm nhau | Ghi lại, làm nếu còn thời gian |

Một lỗi gặp ở ≥ 3 người tham gia thì nâng một mức.

## 4. Sửa: lỗi thường nằm ở đâu

| Loại lỗi | Chỗ sửa | Kiểm hồi quy |
|---|---|---|
| Bỏ sót / gắn sai kỹ năng (CV hoặc JD) | `config/skills.yaml` (alias), `src/skillkit/` | `regress_matching.py` (F1) |
| Thứ tự xếp hạng, tin khác nghề lên cao | `config/ranker.yaml`, `src/ranking/` | `regress_matching.py --db` (nDCG@10, P@10) |
| Giải thích bịa / nói quá / sai giọng | `src/explain/prompt.py`, `guard.py`, `config/explain.yaml` | `regress_matching.py` (Guard 90/90) + `eval_explain.py real-run` |
| 503 khi máy thức dậy | gọi `/health` trước buổi; UptimeRobot (S7-T05) | — |

Mọi PR sửa lỗi UAT phải ghi kết quả `regress_matching.py` trong mô tả PR.

## 5. Rủi ro đã biết trước buổi UAT

- **Tin khác nghề vào Top 10 (ranker-v1.2).** Chấm lại một CV Mobile có thật (03/12): "Fullstack Developer",
  "IT Executive" vào hạng 3–10, khớp kỹ năng (M) chỉ 0,08–0,16, trong khi tin Senior Android tụt xuống
  hạng 128. Nguyên nhân: K và E dạng phân vị đều ≈ 0,99 ở nhóm đầu, M có trọng số 0 nên thứ tự do chênh
  lệch E rất nhỏ quyết định. nDCG@10 trên 30 CV vẫn 0,831 nhưng người dùng sẽ thấy ngay. Nếu UAT gặp,
  đây là lỗi mức cao.
- Giải thích nói quá ở phần "hợp" (S7-D06, 2/20 mẫu).
- Máy thức dậy ~25–40 s, API trả 503 `engine_warming` trong lúc đó.
