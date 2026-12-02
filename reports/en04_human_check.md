# EN-04: kiểm nhãn bằng người (S5-D08)

Nhãn người: {'duy_kiem': 55, 'thinh_chong': 62, 'tung_chong': 57} · nhãn Claude (lượt 1): 620 cặp

Bỏ nhãn chấm dưới 5 giây (chưa kịp đọc): {'duy_kiem': 5, 'tung_chong': 5}

## Người – người (cặp chấm chồng)

| Cặp so | Số cặp | Kappa | Kappa bậc hai | Trùng nhãn | Lệch TB | Lệch ≥ 2 |
|---|---|---|---|---|---|---|
| thinh_chong–tung_chong | 57 | 0.411 | 0.752 | 0.596 | 0.16 | 0 |

## Người – Claude

| Cặp so | Số cặp | Kappa | Kappa bậc hai | Trùng nhãn | Lệch TB | Lệch ≥ 2 |
|---|---|---|---|---|---|---|
| duy_kiem – Claude | 55 | 0.481 | 0.63 | 0.655 | 0.07 | 3 |
| thinh_chong – Claude | 62 | 0.49 | 0.664 | 0.645 | 0.32 | 4 |
| tung_chong – Claude | 57 | 0.257 | 0.621 | 0.456 | 0.19 | 4 |

Lệch TB = nhãn người − nhãn Claude (âm: Claude chấm cao tay hơn).

**Kết luận:** người–Claude đạt ≥ 0,6: có cơ sở dùng 620 nhãn Claude để tính nDCG@10. Kappa người–người (bậc hai): 0.752.
