# Buổi gán nhãn chung EN-04 (S5-D08) · hướng dẫn cho người gán

Mục tiêu buổi: **≥ 310/620 cặp (50%) có nhãn** và đo độ đồng thuận (kappa bậc hai ≥ 0,6).
Hướng dẫn nhãn: `docs/labeling/relevance_guide_v1.md` (có sẵn trong trang, mục "Hướng dẫn nhãn v1").

## Trước buổi (5 phút)

1. Nhận file `label_<tên>.html` từ Duy qua tin nhắn riêng. **Không** đưa file lên git, Drive công
   khai hay dịch vụ khác: trong file có CV thật (đã che thông tin cá nhân, có xin phép).
2. Mở file bằng Chrome hoặc Edge (không cần mạng). Nhãn tự lưu trong trình duyệt; đóng mở lại
   vẫn còn, nhưng **đừng đổi trình duyệt hay xóa dữ liệu trang** giữa buổi.

## Thứ tự cặp trong trang (đã sắp sẵn)

- **~20 cặp đầu là cặp chấm chồng** (một người khác cũng chấm): dùng để đo độ đồng thuận. Chấm
  độc lập, không hỏi nhau.
- Phần còn lại **gom theo từng CV**: đọc kỹ CV một lần rồi chấm liền các tin của CV đó. Dòng trên
  cùng có "CV r03: 5/22" để biết còn bao nhiêu tin của CV đang chấm.
- Trang không hiện điểm, thứ hạng hay hệ thống nào gợi ý cặp: chỉ dựa vào CV và JD.

## Trong buổi (~90 phút)

| Phút | Việc |
|---|---|
| 0–10 | Hiệu chuẩn: Duy chia sẻ màn hình 10 cặp, mỗi người nói nhãn của mình, bàn chỗ lệch theo hướng dẫn v1 |
| 10–45 | Chấm phần 1. Phím tắt: `3` `2` `1` `0` để chấm, `←` `→` để lùi / tới |
| 45 | Bấm **Tải JSONL**, gửi file `labels_<tên>.jsonl` cho Duy (tin nhắn riêng) |
| 45–50 | Duy báo tiến độ, kappa, các cặp lệch ≥ 2 bậc; bàn nhanh nếu kappa < 0,6 |
| 50–85 | Chấm phần 2 |
| 85–90 | Tải JSONL lần cuối, gửi Duy |

Mỗi cặp nên mất 20–40 giây. Trang ghi thời gian chấm từng cặp; cặp dưới 5 giây sẽ được đánh dấu
để xem lại. Phân vân giữa 2 mức thì ghi vào ô Ghi chú (vd "phân vân 2/3, quy tắc 10").

## Duy tổng hợp (sau mỗi lần nhận file)

```bash
# chép labels_<tên>.jsonl vào data/eval/label_pool/labels/
uv run python scripts/build_label_pool.py merge   # % cặp, kappa theo cặp người, cặp lệch, CV đủ
uv run python scripts/build_label_pool.py eval    # nDCG@10 BM25 / vector / hybrid trên CV đủ
```

Kết quả: `reports/en04_label_progress.md` (chỉ số liệu, lên git được); `gold.json`,
`disagree.json`, `eval.json` ở `data/eval/label_pool/` (không lên git). Bất đồng: nhãn chốt lấy
mức thấp hơn (quy tắc 1 của hướng dẫn).
