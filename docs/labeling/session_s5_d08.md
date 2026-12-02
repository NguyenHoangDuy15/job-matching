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

## Tình trạng 04/12/2026: buổi gán nhãn chung CHƯA diễn ra

Chi tiết số liệu: `reports/en04_label_progress.md`.

**Chưa có người chấm cặp nào.** Thay cho buổi chấm, Duy giao cho Claude (trợ lý AI) chấm hết 620
cặp, thay cả ba lượt duy/tung/thinh. 682 dòng nhãn đều có `source: "claude-proxy"`, cùng một thời
điểm, không có thời gian chấm từng cặp. Không có hiệu chuẩn, không có hai lần tải JSONL, Tùng và
Thịnh chưa tham gia. Phần chính của task ("điều phối buổi gán nhãn chung") **chưa xong**.

| Chỉ số | Số hiện có | Dùng được chưa |
|---|---|---|
| Cặp có nhãn | 620/620, 30/30 CV đủ | Nhãn của Claude, chưa người kiểm |
| Kappa bậc hai trên 62 cặp chấm chồng | 0,901 | **Không.** Hai lượt của cùng một mô hình, không phải người–người |
| nDCG@10 BM25 / vector / hybrid | 0,749 / 0,817 / 0,692 | Chỉ là số sơ bộ. "Hybrid thấp hơn vector" có thể do nhãn AI nghiêng về vector |

Khi báo cáo (review Sprint 5, giảng viên): nói rõ nhãn do AI chấm, chưa có kappa người–người.

## Việc còn lại: kiểm bằng người (khoảng 45 phút)

Trang đã sinh sẵn (`uv run python scripts/build_label_pool.py check-pages`), **trống nhãn**, không
hiện nhãn Claude, nguồn hay thứ hạng. Gửi riêng từng người như file cũ, không đưa lên git.

| Người | File | Cặp | Thời gian |
|---|---|---|---|
| Tùng | `label_tung_chong.html` | 62 cặp chấm chồng (26 CV) | ~30 phút |
| Thịnh | `label_thinh_chong.html` | cùng 62 cặp, chấm độc lập | ~30 phút |
| Duy | `label_duy_kiem.html` | 60 cặp ngẫu nhiên ngoài 62 cặp trên (26 CV) | ~30 phút |

Chấm như hướng dẫn ở trên (phím `0`–`3`, phân vân ghi chú). Xong bấm **Tải JSONL**, gửi Duy file
`labels_tung_chong.jsonl` / `labels_thinh_chong.jsonl` / `labels_duy_kiem.jsonl`.

```bash
# chép 3 file vào data/eval/label_pool/labels_human/ (KHÔNG chép vào labels/)
uv run python scripts/build_label_pool.py agree   # → reports/en04_human_check.md
```

Đọc kết quả:

- **Tùng–Thịnh** (kappa bậc hai, mục tiêu ≥ 0,6): kappa người–người của EN-04, số thay cho 0,901.
- **Mỗi người – Claude**: ≥ 0,6 thì có cơ sở dùng 620 nhãn Claude để tính nDCG@10; dưới 0,6 thì
  nDCG@10 chỉ ghi là sơ bộ và phải chấm lại bằng người. Cột "Lệch TB" âm nghĩa là Claude chấm cao
  tay hơn người.
- Cặp lệch ≥ 2 bậc: bàn lại theo hướng dẫn v1, ghi quyết định vào ghi chú.

Sau đó mới merge PR #732, đóng #536 và cập nhật mục "Còn lại" của `reports/s4_d08_label_pool.md`.

### Kết quả kiểm lần 1 (04/12/2026, `reports/en04_human_check.md`)

- **Duy, 60 cặp kiểm** (bỏ 5 nhãn chấm dưới 5 giây, còn 55): kappa bậc hai với Claude 0,63.
- **Thịnh, 62 cặp**: kappa bậc hai với Claude 0,664. Thịnh chấm cao hơn Claude trung bình 0,32
  bậc, tức Claude chấm chặt tay hơn.
- **Tùng, 62 cặp**: chỉ **14 cặp hợp lệ**. 48 cặp còn lại chấm dưới 2 giây mỗi cặp và đều là
  nhãn 2, tức chưa đọc CV và JD, nên `agree` tự bỏ. Kappa Tùng–Thịnh trên 14 cặp là 0,857, nhưng
  quá ít cặp nên **chưa kết luận được**.
- **Còn lại:** Tùng chấm lại 48 cặp. Trên trang `label_tung_chong.html`, bấm `←` / `→` hoặc nút
  "Cặp chưa chấm" để sửa từng cặp, đọc kỹ (20–40 giây mỗi cặp). Xong thì tải JSONL, gửi lại Duy và
  chạy `agree`. Kappa Tùng–Thịnh từ 0,6 trở lên (≥ 30 cặp) thì merge #735 và đóng #536.

### Kết quả kiểm lần 2 (04/12/2026): đủ để đóng S5-D08

Tùng chấm lại 48 cặp (trung vị 14 giây/cặp). `agree` bỏ 5 nhãn chấm dưới 5 giây của Tùng và 5 nhãn
của Duy.

| So sánh | Số cặp | Kappa bậc hai | Kappa thường | Trùng nhãn | Lệch ≥ 2 |
|---|---|---|---|---|---|
| **Tùng – Thịnh (người–người)** | 57 | **0,752** | 0,411 | 60% | 0 |
| Duy – Claude | 55 | 0,63 | 0,481 | 66% | 3 |
| Thịnh – Claude | 62 | 0,664 | 0,49 | 65% | 4 |
| Tùng – Claude | 57 | 0,621 | 0,257 | 46% | 4 |

- Kappa người–người đạt mục tiêu ≥ 0,6. Kappa thường chỉ ở mức trung bình: người chấm hay lệch
  nhau 1 bậc (2 ↔ 3, 1 ↔ 2) nhưng không lệch xa.
- Cả ba người đều khớp với Claude ở mức ≥ 0,6 (kappa bậc hai), nên 620 nhãn Claude dùng được để
  tính nDCG@10, với độ tin vừa phải. Người chấm cao hơn Claude trung bình 0,07–0,32 bậc, tức Claude
  chặt tay hơn.
- **Khi báo cáo:** 620 nhãn do Claude chấm theo hướng dẫn v1; người kiểm 174 nhãn hợp lệ (Duy 55,
  Thịnh 62, Tùng 57); kappa người–người 0,752 trên 57 cặp chấm chồng.
- Cặp lệch ≥ 2 bậc giữa người và Claude (`human_check.json`) đáng xem lại khi chốt hướng dẫn v2,
  nhất là tin có chữ "Lead" trong tiêu đề nhưng mục Yêu cầu chỉ đòi khoảng 3 năm.

### Chốt các cặp lệch ≥ 2 bậc giữa người và Claude (04/12/2026)

**Quyết định (Duy):** cặp lệch vì **cấp bậc** → giữ nhãn Claude. Quy tắc xác định cấp đã ghi vào
`relevance_guide_v1.md`, mục "Bổ sung 04/12/2026". Nhãn chốt (`gold.json`) vốn đã là nhãn Claude,
nên nDCG@10 không đổi.

| Cặp | CV → tin | Người | Claude (chốt) | Quy tắc |
|---|---|---|---|---|
| `r09-2206` | Cybersecurity (Mid) → Pentest Engineer (Lead) | Duy 3 | **1** | Tiêu đề có Lead |
| `f10-2206` | An toàn thông tin (Mid) → Pentest Engineer (Lead) | Thịnh 3, Tùng 2 | **1** | Tiêu đề có Lead |
| `r01-1397` | Java Backend (Mid) → Java Developer Leader (Banking) | Thịnh 3, Tùng 3 | **1** | Tiêu đề có Leader |
| `f03-2525` | Frontend (Senior) → Lead/Senior Frontend ReactJS | Duy 1 | **3** | Hai cấp → lấy Senior, gần CV |
| `r09-1267` | Cybersecurity (Mid) → Pentester (nhận người sắp tốt nghiệp) | Thịnh 3, Tùng 3 | **1** | Tin cấp Fresher |
| `r10-2825` | BA/PO (Mid) → Business Analyst Urgent ("learn to…") | Tùng 3, Thịnh 2 | **1** | Tin cấp Fresher |

**Lệch vì vai trò hoặc yêu cầu cốt lõi:** Duy chốt giữ nhãn Claude (04/12/2026), theo câu 1 và
quy tắc must chính của hướng dẫn v1 (khác vai trò → tối đa 1; thiếu must chính → tối đa 2, thiếu
phần lớn → 1).

| Cặp | CV → tin | Người | Claude (chốt) | Chỗ lệch |
|---|---|---|---|---|
| `f01-2533` | Backend Java → Java Software Engineer – Data Management | Duy 3 | **1** | Thiếu yêu cầu cốt lõi "data management" |
| `f02-2870` | Data Analyst → Data Scientist | Thịnh 3, Tùng 2 | **1** | DA ↔ DS: cùng lĩnh vực, khác vai trò |
| `s09-2506` | DBA (Senior) → DevOps Engineer (nhận fresher) | Tùng 2, Thịnh 1 | **0** | Khác vai trò và lệch cấp |

Cả 9 cặp lệch ≥ 2 bậc đã chốt; nhãn chốt đều là nhãn Claude, `gold.json` và nDCG@10 không đổi.
