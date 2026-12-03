# ranker-v1.3: sàn kỹ năng (trước UAT 22/12)

**Kết quả:** tin mà CV khớp dưới 20% kỹ năng (M < 0,2) bị trừ 10 điểm. Trên 7 CV thật ở production, số tin như vậy trong Top 10 giảm **17 → 0**; nDCG@10 nửa test không giảm (0,831 → 0,838), F1 và Guard không đổi, thời gian chấm không đổi.

## Lỗi

`uat_repro.py show 48 --rerun` (CV Mobile thật, 10 kỹ năng: Android, Flutter, Kotlin…) với ranker-v1.2:

| Hạng | Tin | M |
|---|---|---|
| 3 | Fullstack Developer | 0,08 |
| 4 | Chuyên Viên Công Nghệ Thông Tin | 0,09 |
| 6 | IT Executive | 0,16 |
| 9–10 | Fullstack Developer Java, Golang… · Junior Fullstack Java… | 0,15 · 0,12 |
| 128 | Senior Android Software Engineer Kotlin, Java | 0,46 |

Nguyên nhân: K và E là phân vị trên toàn kho nên cả trăm tin đầu đều ≈ 0,99; M có trọng số 0 (S6-D05) nên thứ tự do chênh lệch E rất nhỏ quyết định. nDCG trung bình 30 CV không lộ ra.

## Chọn cách sửa (nhãn EN-06, 620 cặp)

| Cách | nDCG@10 dev | nDCG@10 test | P@10 test | Δ test so v1.2 (p) |
|---|---|---|---|---|
| v1.2 (M = 0) | 0,870 | 0,831 | 0,713 | — |
| Cộng M 0,05 (bớt E) | 0,864 | 0,824 | 0,733 | −0,008 (0,79) |
| Cộng M 0,10 | 0,834 | 0,800 | 0,700 | −0,032 (0,30) |
| Cộng M 0,15 | 0,813 | 0,761 | 0,647 | −0,070 (0,035) |
| Nhân H với (0,9 + 0,1·M) | 0,836 | 0,802 | 0,693 | −0,029 (0,29) |
| **Sàn: M < 0,2 → −10 điểm** | **0,872** | **0,838** | **0,707** | **+0,007 (0,44)** |
| Sàn: M < 0,2 → −5 điểm | 0,872 | 0,836 | 0,700 | +0,005 (0,53) |
| Sàn: M < 0,25 → −10 điểm | 0,870 | 0,835 | 0,693 | +0,004 (0,71) |

Cộng trọng số cho M làm tụt nDCG (khớp lại kết luận S6-D05), còn sàn thì không làm tụt mà chặn được tin khác nghề. JD không có kỹ năng (M = None) không bị trừ.

## Trên CV thật (production, lượt Top N mới nhất mỗi CV)

| Lượt | CV | M < 0,2 trong Top 10: v1.2 → v1.3 |
|---|---|---|
| #17 | 10 kỹ năng, không chức danh | 5 → 0 |
| #27 | Java Backend, 50 kỹ năng | 0 → 0 (giữ nguyên thứ tự) |
| #28 | 40 kỹ năng | 0 → 0 (giữ nguyên) |
| #29 | 33 kỹ năng | 1 → 0 |
| #35 | KS Intern, 7 kỹ năng | 6 → 0 |
| #46 | Data Analyst | 0 → 0 (giữ nguyên) |
| #48 | Lập trình viên Mobile | 5 → 0 |

#48 sau sửa: Top 10 có Flutter ×2, Android ×3, iOS, Security Mobile, QA Mobile App; còn "MoMo Talent 2027" (M 0,21) và "Backend .NET" (M 0,26).

## Kiểm hồi quy (`regress_matching.py --db`)

| Chỉ số | v1.2 | v1.3 |
|---|---|---|
| F1 dev / test | 0,849 / 0,821 | 0,849 / 0,821 |
| Guard | 90/90 | 90/90 |
| nDCG@10 test | 0,831 | 0,838 |
| P@10 test | 0,713 | 0,707 |

## Thay đổi

- `config/ranker_config.yaml`: `version: ranker-v1.3`, `skill_floor: {min_m: 0.2, penalty: 10}`.
- `src/ranking/components.py`: `combine()` trừ điểm sàn (không âm), `Combined.penalty`. Top N, Chấm 1 JD và HR xếp hạng dùng chung nên cùng luật.
- `src/ranking/rank.py`: đường nhanh (M trọng số 0) chấm tiếp theo thứ tự H trước khi trừ cho tới khi Top N chắc chắn; câu giải thích thêm "trừ 10 điểm vì CV khớp rất ít kỹ năng của tin". Test so với cách tính đầy đủ mọi ứng viên, kể cả sàn rất gắt.
- Web: popover "Điểm tính thế nào?" ghi dòng "Trừ 10 điểm…" khi điểm thấp hơn công thức vì sàn.
- Lượt chấm cũ đã lưu giữ nguyên điểm; giải thích AI cache theo bảng bằng chứng nên tin đổi mức phù hợp sẽ được viết lại ở lượt xem đầu.
