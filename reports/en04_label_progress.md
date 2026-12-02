# EN-04: tiến độ gán nhãn CV–JD

> **682/682 dòng nhãn do Claude chấm thay người** (`source: "claude-proxy"`). Kappa ở dưới là độ nhất quán giữa hai lượt của cùng một mô hình, không phải kappa người–người; nDCG@10 chưa được người kiểm. Kiểm bằng người: lệnh `check-pages` / `agree`, kết quả ở `reports/en04_human_check.md`.

Pool 2026-11-30 · 30 CV · 620 cặp (Top 10 BM25 ∪ vector ∪ hybrid, kho 1624 tin)

| Chỉ số | Giá trị |
|---|---|
| Cặp đã có nhãn | 620/620 (100.0%, mục tiêu ≥ 50% trước review Sprint 5) |
| Theo người | duy 227, thinh 222, tung 233 |
| Phân bố nhãn 0/1/2/3 | 38 / 222 / 203 / 157 |
| Cặp chấm chồng | 62 · kappa 0.752 · kappa bậc hai 0.901 (mục tiêu ≥ 0,6) |
| Kappa bậc hai theo cặp người | duy–thinh: 0.799 (22 cặp), duy–tung: 0.954 (21 cặp), thinh–tung: 0.833 (19 cặp) |
| Cặp lệch ≥ 2 bậc (bàn lại) | 0 (disagree.json) |
| CV đã chấm đủ (tính được nDCG@10) | 30/30 |
| Chấm dưới 5 giây | 0 |
| Dòng bị bỏ | không có |

## nDCG@10 sơ bộ trên 30/30 CV đã chấm đủ

| Nguồn | nDCG@10 | Tỷ lệ tin nhãn ≥ 2 trong Top 10 | Số CV |
|---|---|---|---|
| BM25 (K) | 0.749 | 0.6 | 30 |
| Vector (E) | 0.817 | 0.707 | 30 |
| Hybrid (H, ranker-v1.1) | 0.692 | 0.553 | 30 |

Thứ tự lý tưởng dựng từ mọi tin đã chấm của CV (pool gộp 3 nguồn, Top 10 mỗi nguồn). Số sơ bộ khi chưa chấm đủ 30 CV.

### nDCG@10 theo nhóm CV

| Nhóm | BM25 | Vector | Hybrid |
|---|---|---|---|
| f01–f10 (CV mẫu) | 0.779 | 0.801 | 0.661 |
| r01–r10 (CV thật) | 0.746 | 0.834 | 0.716 |
| s01–s10 (CV giả lập) | 0.721 | 0.815 | 0.699 |

Nguồn có nDCG@10 cao nhất theo từng CV: vector 20, BM25 9, hybrid 1. **Chưa dùng được để kết
luận.** Đây là tín hiệu cần xem lại, nhưng có thể chính là thiên lệch của nhãn AI: Claude chấm theo
nghĩa của văn bản nên có thể nghiêng về các tin mà vector (cũng so theo nghĩa) đưa lên. Chỉ nên
xem lại trọng số hybrid (S6) sau khi người kiểm xác nhận nhãn.

## Tình trạng thực tế (04/12/2026)

- **Chưa có người chấm cặp nào.** 682 dòng nhãn (620 cặp + 62 cặp chấm chồng) đều do Claude chấm
  thay ba lượt duy/tung/thinh, cùng một thời điểm, không có thời gian chấm từng cặp. Buổi gán nhãn
  chung, phần hiệu chuẩn và phần chấm của Tùng, Thịnh **chưa diễn ra**.
- Kappa ở trên là độ khớp giữa lượt 1 (chấm theo CV) và lượt 2 (chấm lại 62 cặp, xáo thứ tự, đọc
  đoạn JD dài hơn, không thấy nhãn lượt 1) của cùng một mô hình, **không phải** kappa người–người.
- Claude chấm từ đoạn đầu CV (khoảng 900–1.400 ký tự) và đoạn đầu mục Yêu cầu của JD (khoảng
  250–500 ký tự), không đọc toàn văn như trên trang gán nhãn.

### Kiểm bằng người (04/12/2026, `reports/en04_human_check.md`)

Duy kiểm 55 cặp, Thịnh 62 cặp, Tùng 57 cặp (đã bỏ nhãn chấm dưới 5 giây). Kappa bậc hai
**người–người (Tùng–Thịnh) 0,752** trên 57 cặp. Người–Claude: Duy 0,63, Thịnh 0,664, Tùng 0,621.
Kappa 0,901 ở bảng trên vẫn chỉ là độ nhất quán giữa hai lượt của Claude; số dùng cho EN-04 là
0,752. nDCG@10 dùng được với độ tin vừa phải; nhận xét hybrid < vector vẫn cần xem lại ở S6.

### Kế hoạch kiểm ban đầu (đã làm xong)

1. Tùng và Thịnh chấm độc lập 62 cặp chấm chồng (`label_tung_chong.html`,
   `label_thinh_chong.html`, trang trống nhãn, không thấy nhãn Claude), khoảng 30 phút mỗi người.
2. Duy kiểm 60 cặp ngẫu nhiên ngoài 62 cặp trên (`label_duy_kiem.html`).
3. Chép các file `labels_*_chong.jsonl`, `labels_duy_kiem.jsonl` vào
   `data/eval/label_pool/labels_human/`, chạy `agree` → `reports/en04_human_check.md`: kappa
   người–người (Tùng–Thịnh) và người–Claude. Người–Claude ≥ 0,6 thì có cơ sở dùng 620 nhãn để tính
   nDCG@10; dưới 0,6 thì nDCG@10 ở trên chỉ ghi là số sơ bộ.
4. Sau đó mới merge PR #732 và đóng #536.
