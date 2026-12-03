# Báo cáo đánh giá xếp hạng v1 (EN-06)

Ngày 02/12/2026 · Duy · Story EN-06 (#422), task S6-D04, S6-D05, S6-D08

**Kết luận.** Với trọng số cũ (ranker-v1.1), hybrid **chưa** tốt hơn từng hệ thành phần: kém
vector-only 0,087 nDCG@10 trên nửa test (p = 0,014). Sau khi tìm lại trọng số trên nửa dev, hybrid
**ranker-v1.2** (K 0,25 · M 0 · E 0,65 · X 0,10, đang chạy từ 02/12) đạt **nDCG@10 0,832** trên nửa
test: hơn v1.1 +0,120 (p = 0,003), hơn BM25-only +0,115 (p < 0,001), hơn vector-only +0,033 nhưng
chênh lệch với vector **chưa có ý nghĩa thống kê** (p = 0,071).

## Dữ liệu và cách đo

- **Tập nhãn EN-04:** 30 CV (10 CV thật đã xin phép, 10 CV mẫu, 10 CV giả lập), 620 cặp CV–tin, nhãn
  phù hợp 0–3. Nhãn do Claude chấm theo hướng dẫn v1, người kiểm lại: kappa người–người 0,752,
  người–Claude 0,62–0,66.
- **Cách đo:** mỗi hệ xếp lại các tin **đã có nhãn** của từng CV; nDCG@10 (nhãn 0–3 làm điểm lợi) và
  P@10 (tỷ lệ tin nhãn ≥ 2 trong 10 tin đầu). Điểm K, M, E, X tính bằng đúng engine đang chạy trên kho
  1.564 tin.
- **Chia dev / test theo CV**, 15/15, chốt trước khi đo (`config/en06_split.yaml`). Trọng số chỉ tìm
  trên nửa dev; nửa test chạy một lần. Khoảng tin cậy 95% bootstrap theo CV; p = kiểm định hoán dấu
  ghép cặp theo CV.

## Bảng 1 · Bốn hệ trên nửa test (15 CV)

![nDCG@10 của 4 hệ trên nửa test](img/en06_4_he.svg)

| Hệ | nDCG@10 [KTC 95%] | P@10 [KTC 95%] | Người: xếp đúng thứ tự* |
|---|---|---|---:|
| BM25-only (K) | 0,717 [0,661; 0,766] | 0,587 [0,480; 0,693] | 47,3% |
| Vector-only (E) | 0,799 [0,754; 0,844] | 0,720 [0,607; 0,820] | 60,6% |
| Hybrid v1.1 (K 0,25 · M 0,35 · E 0,30 · X 0,10) | 0,712 [0,666; 0,766] | 0,593 [0,493; 0,713] | 55,8% |
| **Hybrid v1.2** (K 0,25 · M 0 · E 0,65 · X 0,10) | **0,832** [0,794; 0,869] | **0,720** [0,613; 0,820] | **65,5%** |

\* Trên 165 cặp hai tin cùng CV mà người (Tùng, Thịnh, Duy) chấm khác mức: tỷ lệ hệ đặt tin người
chấm cao hơn lên trước. Nhãn người cho cùng thứ tự với nhãn Claude, nên kết quả không chỉ do nhãn
Claude nghiêng về ngữ nghĩa.

**Vì sao M = 0.** Xếp chỉ bằng M (khớp kỹ năng) đạt nDCG@10 0,687, kém nhất trong các tín hiệu, mà
v1.1 lại cho M trọng số lớn nhất. Cả 10 bộ trọng số tốt nhất trên dev đều có M = 0. M vẫn được tính
và hiển thị (kỹ năng khớp / thiếu, skill gap, bảng 3 nhóm của HR), chỉ không cộng vào điểm.

## Bảng 2 · Theo nhóm nghề của CV (cả 30 CV, nDCG@10)

| Nhóm nghề | Số CV | BM25 | Vector | Hybrid v1.1 | Hybrid v1.2 | Nhận xét |
|---|---:|---:|---:|---:|---:|---|
| Product / BA / Khác | 10 | 0,709 | 0,841 | 0,701 | **0,856** | BA, PO, quản lý dự án, ERP, hỗ trợ IT, DBA, an toàn thông tin, nhúng, UI/UX: từ điển kỹ năng phủ kém các vai trò này nên M kéo v1.1 xuống, còn vector nắm được mô tả công việc |
| Backend | 5 | 0,759 | 0,862 | 0,699 | **0,883** | v1.1 thấp nhất dù kỹ năng backend rõ ràng; một lý do có thể là M chỉ so kỹ năng, không phân biệt Tech Lead với thực tập sinh cùng dùng Java |
| Data & AI | 5 | 0,741 | 0,768 | 0,681 | **0,831** | Nhóm có lợi nhiều nhất khi gộp K với E (+0,06 so với vector-only) |
| Frontend | 3 | 0,754 | 0,834 | **0,857** | 0,819 | Nhóm duy nhất có ≥ 3 CV mà v1.1 hơn v1.2; có thể tên framework (React, Vue, Angular) quyết định nhiều nên M có ích |
| DevOps | 2 | 0,855 | 0,835 | 0,716 | **0,873** | BM25 gần ngang v1.2; có thể vì tên công cụ (Docker, Kubernetes, Terraform) khớp từ khóa tốt |
| QA | 2 | 0,688 | 0,856 | 0,699 | **0,882** | Vector và v1.2 cao hơn hẳn BM25 và v1.1 |
| Mobile | 2 | **0,904** | 0,712 | 0,778 | 0,819 | BM25 tốt nhất, vector kém nhất; có thể vì nền tảng (Flutter, Kotlin, Swift) phải khớp đúng tên |
| Fullstack | 1 | 0,771 | 0,688 | **0,903** | 0,737 | 1 CV, không kết luận |

**Nhận xét chung.** v1.2 tốt nhất ở 5/8 nhóm, chiếm 24/30 CV. Ba nhóm v1.2 thua (Frontend, Mobile,
Fullstack, tổng 6 CV) đều là nhóm mà **tên công nghệ cụ thể** có vẻ quyết định độ phù hợp; ở đó từ
khóa hoặc khớp kỹ năng có ích hơn ngữ nghĩa. Mỗi nhóm chỉ có 1–10 CV nên đây là xu hướng để theo dõi, chưa
đủ để đặt trọng số riêng theo nhóm nghề (cần khoảng ≥ 10 CV mỗi nhóm).

## Hạn chế

- Nhãn chính do Claude chấm; người mới kiểm khoảng 120 cặp.
- 30 CV, 15 CV mỗi nửa: chênh lệch nhỏ hơn khoảng tin cậy không kết luận được. Số trên cả 30 CV gồm
  nửa dev đã dùng để chọn trọng số nên không dùng để kết luận v1.2.
- Tập ứng viên dựng từ Top 10 của 3 hệ v1.1, đo khả năng xếp thứ tự chứ không đo việc tìm tin tốt
  ngoài tập. Với v1.2, 88% tin trong Top 10 trên toàn kho đã có nhãn, nhãn trung bình tăng 1,85 → 2,13.
- Nhóm nghề của CV suy từ chức danh mục tiêu; nhóm "Khác" gồm nhiều vai trò khác nhau.

## Chạy lại

```bash
uv run python scripts/eval_en06.py components   # K, M, E, X của 620 cặp (chỉ đọc DB)
uv run python scripts/eval_en06.py eval         # S6-D04 → reports/en06_eval.md
uv run python scripts/eval_en06.py grid --base-weights '{"K":0.25,"M":0.35,"E":0.3,"X":0.1}'
                                                # S6-D05 → reports/en06_weights.md
uv run python scripts/eval_en06.py report       # số và hình của báo cáo này
```

Bản tiếp theo: [bao_cao_danh_gia_v2.md](bao_cao_danh_gia_v2.md) (S7-D08, 03/12/2026).

Chi tiết: [`reports/en06_eval.md`](../../reports/en06_eval.md) (S6-D04),
[`reports/en06_weights.md`](../../reports/en06_weights.md) (S6-D05). Việc tiếp theo (S7-D08): thêm F1
gắn kỹ năng, độ trễ, chi phí LLM.
