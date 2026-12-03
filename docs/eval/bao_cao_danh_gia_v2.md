# Báo cáo đánh giá v2 (EN-06)

Số liệu chốt ngày 03/12/2026 · Duy · Story EN-06 (#422), task S7-D08 (#590) · Bản trước: [bao_cao_danh_gia_v1.md](bao_cao_danh_gia_v1.md)

> Mọi con số trong file này sinh từ [`v2_numbers.json`](v2_numbers.json) bằng `scripts/eval_report_v2.py render`; test `test_eval_report_v2.py` kiểm báo cáo khớp JSON.

## Tóm tắt

| Chỉ số | Kết quả | Mốc / AC | Đạt? |
|---|---|---|---|
| F1 gắn kỹ năng, gộp 100 JD | **0,832** (50 JD giữ kín: 0,821) | ≥ 0,80 (US-10) | Đạt |
| nDCG@10 hybrid ranker-v1.2, nửa test 15 CV | **0,831** (v1: 0,832) | hơn BM25-only có ý nghĩa thống kê | Đạt (+0,114, p = 0,002) |
| p95 Top N trên production, lượt thành công | **2,2 s** (48 lượt) | ≤ 3 s (EN-07) | Đạt, nhưng 57% lượt chấm bị 503 |
| p95 Top N, 20 người đồng thời | 0,9 s ở 0,5 CPU · 39,4 s ở 0,1 CPU | ≤ 3 s (EN-07) | Chỉ đạt khi ≥ 0,5 CPU |
| Giải thích AI: kỹ năng bịa · p95 | 0 · 1,5 s | 0 kỹ năng bịa (US-14) | Đạt |
| Chi phí LLM | ~0,0013 USD / giải thích · ~0,0011 USD / JD gọi Tầng 3 | Gói miễn phí của Gemini: trả 0 | — |

## 1. F1 gắn kỹ năng cho JD (S7-D05)

![F1 gắn kỹ năng lần 1 và lần 2](img/v2_f1.svg)

| Tập · chỉ kỹ năng | P | R | F1 | Đúng / máy / chuẩn |
|---|---:|---:|---:|---:|
| Lần 1 (S2-D07), 50 JD dev | 0,995 | 0,660 | **0,794** | 394 / 396 / 597 |
| Lần 2 · dev 50 JD | 0,993 | 0,742 | **0,849** | 443 / 446 / 597 |
| Lần 2 · test giữ kín 50 JD | 0,938 | 0,730 | **0,821** | 666 / 710 / 912 |
| **Lần 2 · gộp 100 JD** | 0,959 | 0,735 | **0,832** | 1109 / 1156 / 1509 |

Tập test theo nhóm nghề: Backend 0,944 · Frontend 0,883 · Fullstack 0,830 · QA / Tester 0,805 · DevOps & Cloud 0,788 · Product / BA / Khác 0,779 · Mobile 0,757 · Data & AI 0,755. Theo nguồn: ITviec 0,874 · TopCV 0,807 · VietnamWorks 0,757.

- Từ điển `dict-eb598164`, Tầng 3 (LLM) tắt khi đo: số đo là của từ điển + luật mức, đúng như đường crawl gắn thẻ hằng ngày.
- Nhãn tập test do Claude gán, anh Duy kiểm 15 JD (30%): nhãn Claude gần như không sai nhưng bỏ sót khoảng 7%; số trên đã dùng nhãn sau khi kiểm.
- Máy hầu như không gắn sai (P 0,938) nhưng bỏ sót khoảng một phần tư (R 0,730). Con số trung thực là tập giữ kín 0,821: tập dev tăng nhiều hơn vì từ điển được sửa từ chính lỗi của nó.

## 2. Xếp hạng: nDCG@10 (đo lại trên kho hiện tại)

Đo lại bằng `eval_en06.py components` + `report` trên kho tin và từ điển hiện tại (sau S7-D05). Tập nhãn, cách chia dev/test và cách tính giữ như v1.

![nDCG@10 của 4 hệ trên nửa test](img/v2_ndcg.svg)

| Hệ | nDCG@10 v1 | nDCG@10 v2 [KTC 95%] | P@10 v2 | Người: xếp đúng thứ tự |
|---|---:|---|---:|---:|
| BM25-only (K) | 0,717 | 0,717 [0,659; 0,768] | 0,593 | 46,1% |
| Vector-only (E) | 0,799 | 0,801 [0,757; 0,846] | 0,713 | 60,6% |
| Hybrid v1.1 | 0,712 | 0,722 [0,673; 0,780] | 0,607 | 57,6% |
| **Hybrid v1.2** | 0,832 | **0,831** [0,793; 0,869] | 0,713 | 63,0% |

Trọng số ranker-v1.2: K 0,25 · M 0 · E 0,65 · X 0,10. Trên nửa test, v1.2 hơn BM25-only +0,114 (p = 0,002), hơn v1.1 +0,110 (p = 0,006), hơn vector-only +0,030 nhưng **chưa có ý nghĩa thống kê** (p = 0,112). Cột người: 165 cặp hai tin cùng CV mà người chấm khác mức.

**v1 → v2 gần như không đổi** (chênh ≤ 0,01): từ điển mới làm đổi điểm K (BM25 trên thẻ kỹ năng) và M, nhưng M có trọng số 0 nên thứ tự của hybrid hầu như giữ nguyên.

| Nhóm nghề của CV (cả 30 CV) | Số CV | BM25 | Vector | v1.1 | v1.2 |
|---|---:|---:|---:|---:|---:|
| Product / BA / Khác | 10 | 0,718 | 0,843 | 0,705 | **0,851** |
| Backend | 5 | 0,755 | 0,865 | 0,700 | **0,889** |
| Data & AI | 5 | 0,743 | 0,779 | 0,694 | **0,837** |
| Frontend | 3 | 0,754 | 0,851 | **0,864** | 0,830 |
| DevOps | 2 | 0,855 | 0,829 | 0,731 | **0,878** |
| Mobile | 2 | **0,903** | 0,712 | 0,774 | 0,819 |
| QA | 2 | 0,675 | 0,845 | 0,767 | **0,881** |
| Fullstack | 1 | 0,771 | 0,688 | **0,903** | 0,734 |

Mỗi nhóm chỉ 1–10 CV, số theo nhóm là xu hướng, chưa đủ để đặt trọng số riêng.

## 3. Độ trễ

![p95 độ trễ theo kịch bản](img/v2_latency.svg)

**Production** (`ops.api_metrics`, mọi request thật từ 25/11 đến 03/12, chỉ tính lượt trả 200):

| Endpoint | Số lượt | p50 | p95 | Lâu nhất |
|---|---:|---:|---:|---:|
| `POST /match/jobs` | 48 | 512 ms | 2 196 ms | 2 535 ms |
| `POST /match/single-jd` | 10 | 418 ms | 1 002 ms | 1 179 ms |
| `POST /cv/parse` | 2 | 4 086 ms | 5 298 ms | 5 433 ms |

Lượt chấm (`/match/jobs` + `/match/single-jd`) trả 503 "kho tin chưa sẵn sàng": **94/164 (57%)**. Nguyên nhân là gói Render Free ngủ sau 15 phút không có request; khi thức, API cần thêm khoảng 40 giây để dựng kho tin trong RAM, và trong lúc đó mọi lượt chấm nhận 503. Tức là lượt thành công nhanh, nhưng người dùng đầu tiên sau mỗi lần máy ngủ phải chờ lâu. Số lượt còn ít (phần lớn là nhóm tự thử) nên p95 production chỉ để tham khảo.

**20 người đồng thời** (S7-D04, Docker giới hạn CPU, kho 1.600 tin, mỗi người 1 CV, nghỉ 3–8 s giữa hai lượt):

| Máy | p95 | CPU mỗi lượt | AC ≤ 3 s |
|---|---:|---:|---|
| 0,5 CPU (Render Starter) | 897 ms | 45 ms | Đạt |
| 0,1 CPU (Render Free, sau tối ưu) | 39 397 ms | 121 ms | Không đạt |
| 2 CPU, độ trễ mạng thật VN → Supabase Singapore | 442 ms | 66 ms | Đạt |

**Giải thích AI** (S7-D06, prompt explain-v7, gọi Gemini thật, không tính lượt lấy từ cache): người tìm việc p50 1 212 ms, p95 1 508 ms; nhà tuyển dụng p50 1 139 ms, p95 1 923 ms. Giải thích chỉ tải khi người dùng bấm "Vì sao hợp?" nên không cộng vào thời gian Top N.

## 4. Chi phí LLM

Model: `gemini-3.5-flash-lite`, giá niêm yết gói trả phí 0,30 USD / 1 triệu token vào, 2,50 USD / 1 triệu token ra (`config/llm.yaml`). Nhóm đang dùng **gói miễn phí nên thực trả 0**; các số dưới là chi phí ước tính nếu bật billing.

| Việc | Nguồn số | Lượt gọi LLM | Token vào / ra | Chi phí ước tính | Mỗi lượt |
|---|---|---:|---|---:|---:|
| Tầng 3 gắn kỹ năng JD (crawl + `/jd/parse`) | production 01/12–03/12 | 226 (+ 321 lượt trúng cache) | 686.376 / 20.969 | 0,256 USD | 0,0011 USD |
| Giải thích cho người tìm việc | S7-D06, 30 mẫu | 32 (30 giải thích, gồm lượt thử lại) | 61.966 / 7.876 | 0,038 USD | 0,0013 USD / giải thích |
| Giải thích cho nhà tuyển dụng | S7-D06, 30 mẫu | 26 (24 giải thích mới) | 46.972 / 6.162 | 0,029 USD | 0,0012 USD / giải thích |

**Dự tính mỗi tháng nếu bật billing:** Tầng 3 bị chặn tối đa 150 lượt gọi mỗi lượt crawl, nên trần là ~5,1 USD/tháng (thực tế thấp hơn vì JD cũ dùng cache). Giải thích: 1.000 giải thích mới mỗi tháng ≈ 1,28 USD; giải thích đã xem được lưu theo (CV, JD) nên xem lại không tốn thêm. Mỗi giải thích dùng khoảng 1.936 token vào, chủ yếu là luật và ví dụ trong prompt.

Giải thích AI chưa có lượt dùng thật trên production (`ops.llm_usage` chưa có dòng `explain`), nên số giải thích lấy từ bộ đánh giá S7-D06.

## 5. Hạn chế

- nDCG@10: nhãn chính do Claude chấm (người kiểm khoảng 120 cặp, kappa người–Claude 0,62–0,66); 15 CV mỗi nửa nên khoảng tin cậy rộng; tập ứng viên dựng từ Top 10 của 3 hệ v1.1 nên đo khả năng xếp thứ tự, không đo việc tìm tin tốt ngoài tập.
- F1: nhãn tập test do Claude gán, mới kiểm tay 30%; Tầng 3 tắt khi đo nên F1 thật trên production (có LLM cho JD ít kỹ năng) có thể cao hơn một chút.
- Độ trễ production: mới 48 lượt Top N và 10 lượt Chấm 1 JD thành công, phần lớn của nhóm; chưa có kiểm thử tải trên Render thật (chờ chốt máy chủ).
- Chi phí: dựa trên giá niêm yết đọc ngày 01/12/2026 và lượng dùng của tuần đầu.

## 6. Chạy lại

```bash
uv run python scripts/eval_en06.py components     # K, M, E, X của 620 cặp (chỉ đọc DB)
uv run python scripts/eval_en06.py report         # → data/eval/label_pool/en06_report.json
uv run python scripts/eval_extraction_v2.py score --name eval_extraction_s7d05_sau_kt
uv run python scripts/eval_report_v2.py collect --db   # gom số → docs/eval/v2_numbers.json
uv run python scripts/eval_report_v2.py render         # → báo cáo này + 3 hình
```
