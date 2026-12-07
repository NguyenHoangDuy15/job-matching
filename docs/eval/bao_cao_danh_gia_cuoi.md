# Báo cáo đánh giá cuối (EN-08)

Số liệu chốt ngày 07/12/2026 · Duy · Story EN-08 (#431), task S8-D01 (#595) · Các bản trước: [v1](bao_cao_danh_gia_v1.md), [v2](bao_cao_danh_gia_v2.md)

> Mọi con số trong file này, kể cả cột “Đạt?”, sinh từ [`final_numbers.json`](final_numbers.json) bằng `scripts/eval_report_final.py render`; test `test_eval_report_final.py` kiểm báo cáo khớp JSON.

## Tóm tắt

| Chỉ số | Kết quả | AC | Đạt? |
|---|---|---|---|
| F1 gắn kỹ năng, gộp 100 JD | **0,832** (50 JD giữ kín: 0,821) | ≥ 0,80 (US-10) | Đạt |
| nDCG@10 hybrid ranker-v1.3, nửa test 15 CV | **0,838** [0,798; 0,876] | hơn BM25-only có ý nghĩa thống kê (EN-06) | Đạt (+0,121, p < 0,001) |
| P@10 hybrid, nửa test | **0,707** (BM25-only 0,593) | — (đo kèm) | — |
| p95 Top N production, lượt thành công | **2,2 s** (49 lượt) | ≤ 3 s (EN-07) | Đạt |
| p95 Top N, 20 người đồng thời (Docker) | 0,9 s ở 0,5 CPU · 39,4 s ở 0,1 CPU | ≤ 3 s (EN-07) | Chỉ đạt khi ≥ 0,5 CPU (chưa đo k6 trên máy chủ thật) |
| Giải thích AI: kỹ năng bịa (60 mẫu) · Guard bắt câu sửa | **0** · **90/90** | 0 kỹ năng bịa (US-14, US-30) | Đạt |
| Chi phí LLM | ~0,0013 USD / giải thích · ~0,0011 USD / JD gọi Tầng 3 | gói miễn phí Gemini | — |
| UAT (US-33) | chờ buổi UAT 22/12 | ≥ 8 người tìm việc + 2 HR | — |

## 1. F1 gắn kỹ năng cho JD

Đơn vị chấm: cặp (JD, kỹ năng) có mức bắt buộc / ưu tiên. 50 JD dev (S2-D07) + 50 JD giữ kín lấy từ tin đang mở (S7-D05), nhãn chuẩn của tập giữ kín commit trước khi sửa từ điển. Mô hình `dict-eb598164+rules-v1-eb5abe00+jev_local_v1`, Tầng 3 (LLM) tắt khi đo.

![F1](img/final_f1.svg)

| Tập | Precision | Recall | F1 | Đúng / máy / chuẩn |
|---|---|---|---|---|
| Lần 1 · 50 JD dev | 0,995 | 0,660 | 0,794 | 394 / 396 / 597 |
| Lần 2 · 50 JD dev | 0,993 | 0,742 | 0,849 | 443 / 446 / 597 |
| Lần 2 · 50 JD giữ kín | 0,938 | 0,730 | 0,821 | 666 / 710 / 912 |
| **Lần 2 · gộp 100 JD** | 0,959 | 0,735 | 0,832 | 1109 / 1156 / 1509 |

F1 tập giữ kín theo nhóm nghề: Backend 0,944 · Frontend 0,883 · Fullstack 0,830 · QA / Tester 0,805 · DevOps & Cloud 0,788 · Product / BA / Khác 0,779 · Mobile 0,757 · Data & AI 0,755.

Theo nguồn: ITviec 0,874 · TopCV 0,807 · VietnamWorks 0,757.

Precision cao (≥ 0,94) còn recall ~0,73: lỗi chủ yếu là bỏ sót — kỹ năng ngoài từ điển hoặc cách viết lạ. Tầng 3 (LLM) chỉ chạy cho JD ít hơn 3 kỹ năng nên không bù phần này.

## 2. Xếp hạng: nDCG@10 và P@10

620 cặp CV–JD gán nhãn mức phù hợp 0–3 (EN-04), 30 CV chia đôi dev/test theo CV; số dưới đây là nửa test (15 CV). Trọng số ranker-v1.3: K 0,25 · M 0,00 · E 0,65 · X 0,10; sàn kỹ năng: tin CV khớp dưới 20% kỹ năng (M < 0,2) bị trừ 10 điểm. P@10 = tỷ lệ tin trong Top 10 có nhãn ≥ 2. Khoảng tin cậy 95% bằng bootstrap theo CV, p của phép kiểm hoán vị ghép cặp.

![nDCG@10](img/final_ndcg.svg)

![P@10](img/final_p10.svg)

| Hệ | nDCG@10 [KTC 95%] | P@10 [KTC 95%] | Người: xếp đúng thứ tự |
|---|---|---|---|
| BM25-only (K) | 0,717 [0,659; 0,768] | 0,593 [0,487; 0,700] | 0,461 |
| Vector-only (E) | 0,803 [0,758; 0,847] | 0,720 [0,607; 0,820] | 0,606 |
| Hybrid v1.1 | 0,722 [0,673; 0,780] | 0,607 [0,507; 0,727] | 0,576 |
| **Hybrid v1.3** | **0,838** [0,798; 0,876] | 0,707 [0,613; 0,793] | 0,624 |

Hybrid ranker-v1.3 hơn BM25-only 0,121 (p < 0,001), hơn hybrid v1.1 0,116 (p = 0,005), hơn vector-only 0,035 (p = 0,064, chưa có ý nghĩa thống kê). Cột “Người” là tỷ lệ cặp tin xếp đúng thứ tự trên 165 cặp do người chấm.

nDCG@10 theo nhóm nghề của CV (cả 30 CV, nhóm ít CV dao động mạnh):

| Nhóm | Số CV | BM25-only | Vector-only | Hybrid |
|---|---|---|---|---|
| Product / BA / Khác | 10 | 0,718 | 0,843 | 0,847 |
| Backend | 5 | 0,755 | 0,865 | 0,890 |
| Data & AI | 5 | 0,743 | 0,778 | 0,836 |
| Frontend | 3 | 0,754 | 0,851 | 0,831 |
| DevOps | 2 | 0,855 | 0,829 | 0,877 |
| Mobile | 2 | 0,903 | 0,712 | 0,902 |
| QA | 2 | 0,675 | 0,858 | 0,881 |
| Fullstack | 1 | 0,771 | 0,688 | 0,734 |

## 3. Độ trễ

![p95](img/final_latency.svg)

**Production** (Render Free 0,1 CPU, 25/11/2026 → 07/12/2026, 280 request, chỉ lượt trả 200):

| Chức năng | Số lượt | p50 | p95 | Lâu nhất |
|---|---|---|---|---|
| Việc phù hợp (Top N) | 49 | 534 ms | 2 192 ms | 2 535 ms |
| Chấm 1 JD | 12 | 418 ms | 1 368 ms | 1 599 ms |
| Đọc CV | 4 | 2 772 ms | 5 039 ms | 5 433 ms |
| HR đọc JD | 3 | 3 864 ms | 16 221 ms | 17 594 ms |
| HR gửi lô CV đi đọc | 1 | 1 994 ms | 1 994 ms | 1 994 ms |
| HR xếp hạng ứng viên | 1 | 1 935 ms | 1 935 ms | 1 935 ms |

HR đọc JD: p95 16 221 ms trên 3 lượt, vượt AC ≤ 10 s của S5-D03 (đo local p95 44 ms, chưa gồm Tầng 3). Cần tách thời gian máy thức dậy và Tầng 3 (LLM) bằng `scripts/bench_jd_parse.py` trên Render.

Lượt chấm (Top N, Chấm 1 JD, HR xếp hạng): 62/169 trả 200; 94 lượt (56%) nhận 503 `engine_warming` vì máy đang thức dậy sau 15 phút không dùng.

**Máy thức dậy** (dựng kho tin trong RAM, S7-D04):

| Đo | Trước tối ưu | Sau tối ưu (#771) |
|---|---|---|
| Docker 0,1 CPU | 84–97 s | 51–53 s |
| Render (production) | 41,6 s | đo lại sau khi deploy |

**20 người đồng thời:**

| Máy (Docker, S7-D04) | p50 | p95 | CPU / lượt |
|---|---|---|---|
| 0,5 CPU | 270 ms | 897 ms | 45 ms |
| 0,1 CPU | — | 39 397 ms | 121 ms |
| 2 CPU, mạng VN | 305 ms | 442 ms | 66 ms |

## 4. Giải thích AI

| Bộ đánh giá (prompt explain-v7) | Người tìm việc | Nhà tuyển dụng |
|---|---|---|
| Số mẫu | 30 | 30 |
| Kỹ năng bịa sau Guard | 0 | 0 |
| LLM viết / mẫu cứng | 30 / 0 | 29 / 1 |
| p50 / p95 | 1 212 ms / 1 508 ms | 1 139 ms / 1 923 ms |

Guard bắt 90/90 câu bị sửa có chủ ý (chèn kỹ năng ngoài bảng, khai sai mức bằng chứng, nói kỹ năng thiếu như điểm hợp).

Trên production chưa có lượt giải thích nào được ghi (`ops.llm_usage`, `/explain`).

## 5. Chi phí LLM

| Dùng cho | Lượt gọi | Cache | Token vào / ra | Chi phí (USD) | Số ngày |
|---|---|---|---|---|---|
| Tầng 3 gắn kỹ năng JD | 279 | 951 | 852.227 / 27.277 | 0,3173 | 7 |

Mỗi giải thích ~0,0013 USD (~1,28 USD / 1.000 lượt), mỗi JD gọi Tầng 3 ~0,0011 USD; trần 150 lượt Tầng 3 mỗi lần crawl → tối đa ~5,1 USD / tháng. Giá theo bảng giá trả phí của Gemini; dự án dùng gói miễn phí nên thực trả 0.

## 6. Dùng thử với người dùng thật (UAT, US-33)

Chờ UAT buổi 1 (22/12) và buổi 2. Sau buổi 2, người điều phối điền số tổng hợp theo mẫu `docs/eval/uat_summary.example.json`, rồi chạy `collect --uat` + `render`.

## 7. Hạn chế

- **Nhãn đánh giá.** nDCG@10 dùng nhãn Claude chấm, người kiểm 165 cặp; nhãn F1 tập giữ kín do Claude gán, kiểm tay 30%. Con số là ước lượng của chất lượng, không phải phán xét của người dùng.
- **Cỡ mẫu nhỏ.** 15 CV mỗi nửa nên KTC nDCG@10 rộng khoảng ±0,04; hybrid chưa hơn vector-only có ý nghĩa thống kê. Nhóm nghề ít CV (Fullstack, Mobile, DevOps) chỉ 1–3 CV.
- **Tập ứng viên của nDCG.** Dựng từ Top 10 của 3 hệ v1.1 nên đo khả năng xếp thứ tự trong tập đó, không đo việc tìm được tin tốt nằm ngoài.
- **Tin khác nghề trong Top 10.** Với M có trọng số 0 và K, E dạng phân vị bão hòa ở nhóm đầu, ranker-v1.2 đưa tin Fullstack / IT chung vào hạng 3–10 của một CV Mobile (`uat_repro.py`, 03/12); nDCG trung bình không lộ ra. ranker-v1.3 thêm sàn kỹ năng: trên 7 CV thật số tin M < 0,2 trong Top 10 giảm 17 → 0 (`reports/s8_ranker_v13_san_ky_nang.md`). Còn lại: tin khớp 20–30% kỹ năng không bị trừ, tin không ghi kỹ năng (M không xác định) cũng không.
- **Recall gắn kỹ năng ~0,73.** Kỹ năng ngoài từ điển và cách viết lạ bị bỏ sót; khoảng cách kỹ năng và M thiếu theo.
- **Giải thích AI nói quá.** 2/20 giải thích thật nói “đáp ứng đúng yêu cầu” khi còn thiếu kỹ năng (S7-D06); Guard chặn kỹ năng bịa, chưa chặn cách nói này. Giải thích cho HR mới đọc ca ứng viên điểm cao.
- **Hạ tầng miễn phí.** Render Free 0,1 CPU ngủ sau 15 phút: lượt đầu sau khi ngủ nhận 503 trong lúc máy thức; 20 người đồng thời chỉ đạt AC 3 s khi ≥ 0,5 CPU.
- **Lượng dùng thật ít.** Số production chủ yếu từ nhóm phát triển và buổi UAT; chi phí dựa trên giá niêm yết và lượng dùng ngắn ngày.

## 8. Chạy lại

```bash
uv run python scripts/eval_en06.py components     # K, M, E, X của 620 cặp (chỉ đọc DB)
uv run python scripts/eval_en06.py report         # → data/eval/label_pool/en06_report.json
uv run python scripts/eval_explain.py control     # Guard 90 câu sửa có chủ ý
uv run python scripts/eval_report_final.py collect --db --since 2026-12-21 \
    --k6 <k6_summary.json> --uat docs/eval/uat_summary.json
uv run python scripts/eval_report_final.py render  # → báo cáo này + 4 hình
```
