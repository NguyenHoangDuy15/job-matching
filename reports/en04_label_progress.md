# EN-04: tiến độ gán nhãn CV–JD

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

Nguồn có nDCG@10 cao nhất theo từng CV: vector 20, BM25 9, hybrid 1. Hybrid (ranker-v1.1) thấp
hơn vector ở cả ba nhóm: cần xem lại trọng số trộn và luật lọc trước khi kết luận (S6).

## Nguồn nhãn (đọc trước khi dùng số liệu)

Buổi 04/12/2026: **toàn bộ 682 dòng nhãn (620 cặp + 62 cặp chấm chồng) do Claude (trợ lý AI)
chấm thay cả ba người** theo hướng dẫn v1, theo yêu cầu của Duy. Tùng và Thịnh chưa chấm cặp
nào. Mỗi dòng trong `labels_<tên>.jsonl` có `source: "claude-proxy"`; tên người chỉ là tên lượt
được giao trong `assignment.json`.

- **Kappa ở trên không phải độ đồng thuận giữa người với người.** Nó là độ nhất quán giữa lượt 1
  (chấm theo CV) và lượt 2 (chấm lại 62 cặp chấm chồng: xáo thứ tự, đọc đoạn JD dài hơn, không
  hiện nhãn lượt 1) của cùng một mô hình, nên gần như chắc chắn cao hơn kappa thật.
- Không có thời gian chấm từng cặp (`ms`), nên dòng "Chấm dưới 5 giây" luôn bằng 0.
- Nhãn chấm từ đoạn đầu CV (khoảng 900–1.400 ký tự) và đoạn đầu mục Yêu cầu của JD (khoảng
  250–500 ký tự), không đọc toàn văn như trên trang gán nhãn.
- Để có kappa người–người cho EN-04: Tùng và Thịnh chấm độc lập 62 cặp chấm chồng (khoảng 30
  phút mỗi người), rồi chạy lại `merge` với nhãn của họ thay cho lượt 2. Nên chấm thêm khoảng
  10% cặp ngẫu nhiên để đo độ lệch giữa người và Claude trước khi dùng nDCG@10 làm số chính thức.
