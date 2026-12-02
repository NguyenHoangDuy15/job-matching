# EN-06 · S6-D04: BM25-only, vector-only, hybrid trên tập nhãn EN-04

Kho tin 1564 tin (dựng 2026-12-02), ranker `ranker-v1.1` (trọng số K 0.25, M 0.35, E 0.3, X 0.1), model `cf/baai/bge-m3`. Tập nhãn: pool 2026-11-30, 30 CV, 620 cặp; 21 tin đã đóng chấm theo nội dung lưu trong DB.

Giao thức: mỗi hệ xếp lại CÙNG các tin đã có nhãn của từng CV (condensed list) → nDCG@10 (nhãn 0–3 làm gain) và P@10 (nhãn ≥ 2 là liên quan). Dev / test chia theo CV, phân tầng theo nhóm nghề và nguồn (`config/en06_split.yaml`, seed 422). Khoảng tin cậy 95% bootstrap theo CV; p = kiểm định hoán dấu ghép cặp theo CV.

**Kết luận (nửa test):** Vector-only (E) cao nhất, nDCG@10 0,799, P@10 0,720. Hybrid (ranker-v1.1) đạt 0,712: kém vector 0,087 nDCG@10 (p = 0,014, có ý nghĩa thống kê), ngang BM25. Với trọng số hiện tại, hybrid CHƯA tốt hơn từng hệ thành phần → S6-D05 tìm lại trọng số trên nửa dev.

## Nửa test (15 CV) — số báo cáo EN-06

| Hệ | nDCG@10 | KTC 95% | P@10 | KTC 95% |
|---|---:|---|---:|---|
| BM25-only (K) | 0,717 | [0,661; 0,766] | 0,587 | [0,480; 0,693] |
| Vector-only (E) | 0,799 | [0,754; 0,844] | 0,720 | [0,607; 0,820] |
| Hybrid (H) | 0,712 | [0,666; 0,766] | 0,593 | [0,493; 0,713] |

| So sánh | Δ nDCG@10 | p | Δ P@10 | p |
|---|---:|---:|---:|---:|
| Hybrid − BM25 | -0,005 | 0,886 | 0,007 | 1,000 |
| Hybrid − Vector | -0,087 | 0,014 | -0,127 | 0,060 |

## Nửa dev (15 CV)

| Hệ | nDCG@10 | KTC 95% | P@10 | KTC 95% |
|---|---:|---|---:|---|
| BM25-only (K) | 0,785 | [0,736; 0,830] | 0,620 | [0,480; 0,740] |
| Vector-only (E) | 0,838 | [0,795; 0,875] | 0,700 | [0,553; 0,833] |
| Hybrid (H) | 0,740 | [0,688; 0,787] | 0,600 | [0,480; 0,707] |

| So sánh | Δ nDCG@10 | p | Δ P@10 | p |
|---|---:|---:|---:|---:|
| Hybrid − BM25 | -0,045 | 0,262 | -0,020 | 0,812 |
| Hybrid − Vector | -0,098 | 0,024 | -0,100 | 0,107 |

## Cả 30 CV

| Hệ | nDCG@10 | KTC 95% | P@10 | KTC 95% |
|---|---:|---|---:|---|
| BM25-only (K) | 0,751 | [0,714; 0,787] | 0,603 | [0,517; 0,690] |
| Vector-only (E) | 0,818 | [0,788; 0,849] | 0,710 | [0,620; 0,797] |
| Hybrid (H) | 0,726 | [0,689; 0,760] | 0,597 | [0,520; 0,670] |

| So sánh | Δ nDCG@10 | p | Δ P@10 | p |
|---|---:|---:|---:|---:|
| Hybrid − BM25 | -0,025 | 0,331 | -0,007 | 0,933 |
| Hybrid − Vector | -0,093 | < 0,001 | -0,113 | 0,009 |

## Theo nhóm nghề của CV (cả 30 CV, nDCG@10 / P@10)

| Nhóm nghề | Số CV | BM25 | Vector | Hybrid |
|---|---:|---|---|---|
| Product / BA / Khác | 10 | 0,709 / 0,61 | 0,841 / 0,78 | 0,701 / 0,62 |
| Backend | 5 | 0,759 / 0,56 | 0,862 / 0,64 | 0,699 / 0,54 |
| Data & AI | 5 | 0,741 / 0,66 | 0,768 / 0,72 | 0,681 / 0,54 |
| Frontend | 3 | 0,754 / 0,37 | 0,834 / 0,57 | 0,857 / 0,57 |
| QA | 2 | 0,688 / 0,60 | 0,856 / 0,90 | 0,699 / 0,60 |
| DevOps | 2 | 0,855 / 1,00 | 0,835 / 0,95 | 0,716 / 0,75 |
| Mobile | 2 | 0,904 / 0,50 | 0,712 / 0,35 | 0,778 / 0,45 |
| Fullstack | 1 | 0,771 / 0,60 | 0,688 / 0,60 | 0,903 / 1,00 |

## Chẩn đoán: xếp chỉ bằng một thành phần (cả 30 CV)

| Xếp theo | nDCG@10 | P@10 | Số cặp thiếu thành phần (/620) |
|---|---:|---:|---:|
| M · khớp kỹ năng | 0,687 | 0,567 | 3 |
| X · kinh nghiệm | 0,826 | 0,723 | 80 |

Hòa điểm xếp theo E. X bằng 1 ở phần lớn cặp nên thứ tự "chỉ X" thực chất là E sau khi đẩy tin thiếu kinh nghiệm xuống: không có nghĩa X một mình tốt. M là thành phần có trọng số lớn nhất (0,35) nhưng xếp kém nhất: ứng viên đầu tiên để S6-D05 chỉnh.

## Phép kiểm phụ trên nhãn người

117 cặp có nhãn người (Tùng, Thịnh chấm chồng; Duy kiểm; bỏ nhãn < 5 giây). Trong cùng CV, với hai tin người chấm khác mức: hệ có xếp tin người chấm cao hơn lên trước không.

| Hệ | Thứ tự đúng | Số cặp so |
|---|---:|---:|
| BM25-only (K) | 0,473 | 165 |
| Vector-only (E) | 0,606 | 165 |
| Hybrid (H) | 0,558 | 165 |

## Đối chiếu số S5-D08 (Top 10 đóng băng lúc dựng pool, 30 CV)

| Hệ | nDCG@10 |
|---|---:|
| BM25-only (K) | 0,749 |
| Vector-only (E) | 0,817 |
| Hybrid (H) | 0,692 |

## Hạn chế

- Nhãn chính do Claude chấm (kiểm bằng người: kappa người–Claude 0,62–0,66, người–người 0,752); Claude chấm theo nghĩa nên có thể nghiêng về vector.
- 15 CV mỗi nửa: khoảng tin cậy rộng; chỉ kết luận khi p < 0,05.
- Pool dựng từ Top 10 của chính 3 hệ (ranker-v1.1): xếp lại tập đã chấm đo khả năng xếp thứ tự, không đo khả năng tìm tin tốt ngoài pool.
