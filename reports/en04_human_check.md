# EN-04: kiểm nhãn bằng người (S5-D08)

Nhãn người: {'duy_kiem': 55, 'thinh_chong': 62, 'tung_chong': 14} · nhãn Claude (lượt 1): 620 cặp

Bỏ nhãn chấm dưới 5 giây (chưa kịp đọc): {'duy_kiem': 5, 'tung_chong': 48}

## Người – người (cặp chấm chồng)

| Cặp so | Số cặp | Kappa | Kappa bậc hai | Trùng nhãn | Lệch TB | Lệch ≥ 2 |
|---|---|---|---|---|---|---|
| thinh_chong–tung_chong | 14 | 0.857 | 0.857 | 0.929 | -0.07 | 0 |

## Người – Claude

| Cặp so | Số cặp | Kappa | Kappa bậc hai | Trùng nhãn | Lệch TB | Lệch ≥ 2 |
|---|---|---|---|---|---|---|
| duy_kiem – Claude | 55 | 0.481 | 0.63 | 0.655 | 0.07 | 3 |
| thinh_chong – Claude | 62 | 0.49 | 0.664 | 0.645 | 0.32 | 4 |
| tung_chong – Claude | 14 | 0.375 | 0.545 | 0.643 | 0.21 | 0 |

Lệch TB = nhãn người − nhãn Claude (âm: Claude chấm cao tay hơn).

**Kết luận:** người–Claude đạt ≥ 0,6: có cơ sở dùng 620 nhãn Claude để tính nDCG@10. Kappa người–người: chưa đủ cặp chấm chồng hợp lệ (cần ≥ 30), chưa kết luận được. Dưới 30 cặp, không tính vào kết luận: thinh_chong–tung_chong, tung_chong.
