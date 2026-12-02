# EN-06 · S6-D05: tìm trọng số hybrid trên nửa dev, báo kết quả trên nửa test

**Trọng số chọn trên dev:** K 0,25, M 0,00, E 0,65, X 0,10 (hiện tại ranker-v1.1: K 0,25, M 0,35, E 0,30, X 0,10). Trên nửa test: nDCG@10 0,712 → 0,832 (Δ 0,120, p = 0,003), P@10 0,593 → 0,720. Quy tắc cập nhật (test nDCG@10 tăng ≥ 0.01 và P@10 test không giảm): **ĐẠT** → cập nhật `config/ranker_config.yaml`.

Giao thức: thử mọi bộ trọng số K, M, E, X là bội của 0,05, tổng 1 (1771 bộ), H tính như production (`combine`). Chọn CHỈ trên nửa dev theo quy tắc chốt trước: nDCG@10 dev cao nhất → hòa thì P@10 → hòa nữa thì gần trọng số hiện tại nhất. Nửa test chạy một lần với bộ đã chọn.

## Trước / sau

| Tập | nDCG@10 trước | nDCG@10 sau | Δ [KTC 95%] | p | P@10 trước | P@10 sau | Vector-only nDCG@10 |
|---|---:|---:|---|---:|---:|---:|---:|
| Nửa test (15 CV) | 0,712 | 0,832 | 0,120 [0,054; 0,182] | 0,003 | 0,593 | 0,720 | 0,799 |
| Nửa dev (15 CV, đã dùng để chọn) | 0,740 | 0,866 | 0,127 [0,055; 0,203] | 0,005 | 0,600 | 0,707 | 0,838 |
| Cả 30 CV | 0,726 | 0,849 | 0,123 [0,075; 0,173] | < 0,001 | 0,597 | 0,713 | 0,818 |

Hybrid mới so với vector-only trên test: p = 0,071.

## 10 bộ tốt nhất trên dev

| # | K | M | E | X | nDCG@10 dev | P@10 dev |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0,25 | 0,00 | 0,65 | 0,10 | 0,866 | 0,707 |
| 2 | 0,25 | 0,00 | 0,70 | 0,05 | 0,866 | 0,720 |
| 3 | 0,45 | 0,00 | 0,35 | 0,20 | 0,866 | 0,700 |
| 4 | 0,20 | 0,00 | 0,75 | 0,05 | 0,866 | 0,727 |
| 5 | 0,20 | 0,00 | 0,70 | 0,10 | 0,866 | 0,713 |
| 6 | 0,40 | 0,00 | 0,50 | 0,10 | 0,866 | 0,707 |
| 7 | 0,45 | 0,00 | 0,50 | 0,05 | 0,866 | 0,720 |
| 8 | 0,25 | 0,00 | 0,55 | 0,20 | 0,865 | 0,700 |
| 9 | 0,25 | 0,00 | 0,60 | 0,15 | 0,865 | 0,700 |
| 10 | 0,45 | 0,00 | 0,40 | 0,15 | 0,865 | 0,707 |

Vùng gần đỉnh (nDCG@10 dev cách bộ tốt nhất ≤ 0,005): 47 bộ, trọng số trung bình K 0,31, M 0,00, E 0,46, X 0,23.

## Đổi vai dev / test (chỉ tham khảo, không dùng để quyết định)

Tìm trên test được K 0,40, M 0,00, E 0,40, X 0,20; chấm trên dev: 0,858 (bộ chọn trên dev đạt 0,866 trên dev).

## Kiểm trên nhãn người

165 cặp tin cùng CV mà người chấm khác mức: hybrid xếp đúng thứ tự 0,558 → 0,654 (vector-only 0,606).

## Nếu giữ M tối thiểu (tham khảo cho quyết định sản phẩm)

| M tối thiểu | Trọng số tốt nhất trên dev | nDCG@10 test | P@10 test | Đạt quy tắc |
|---:|---|---:|---:|---|
| 0,05 | K 0,40, M 0,05, E 0,45, X 0,10 | 0,813 | 0,720 | có |
| 0,10 | K 0,45, M 0,10, E 0,35, X 0,10 | 0,781 | 0,693 | có |
| 0,15 | K 0,60, M 0,15, E 0,15, X 0,10 | 0,732 | 0,633 | có |
| 0,20 | K 0,60, M 0,20, E 0,10, X 0,10 | 0,714 | 0,620 | không |

## Kiểm trên toàn kho (Top 10 thật, 30 CV)

Tin trong Top 10 đã có nhãn: 274/300 → 263/300; nhãn trung bình của chúng 1,85 → 2,13. Độ phủ nhãn cao nên kết quả đo trên tập đã có nhãn áp dụng được cho Top N thật.

## Hạn chế

- 15 CV mỗi nửa: chênh lệch nhỏ hơn khoảng tin cậy không kết luận được.
- Nhãn chính do Claude chấm (kiểm bằng người, xem `reports/en06_eval.md`).
- Đánh giá trên tin đã có nhãn (pool dựng từ ranker-v1.1); độ phủ nhãn của Top 10 trên toàn kho với trọng số mới: xem mục kiểm tra toàn kho (nếu cập nhật).
