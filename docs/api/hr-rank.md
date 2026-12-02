# HR xếp hạng ứng viên: `POST /match/hr-rank` + `api.hr_ranked_top`

Dành cho FE trang **Ứng viên của JD** (S6-T04). Chấm một lần, sau đó đổi N / lọc **không chấm
lại**.

## 1. Chấm: `POST /match/hr-rank` (FastAPI, JWT của HR)

```json
{ "job_id": 3, "force": false }
```

| Trường trả về | Ý nghĩa |
|---|---|
| `request_id` | Lượt chấm (`app.match_requests`) |
| `ranked_count` | Số CV đã xếp hạng (≤ 50) |
| `engine_version` | `hr-rank-v2+<ranker>`: cùng engine với phía ứng viên (S6-D01) |
| `corpus_size` | Số tin trong kho dùng tính phân vị K/E |
| `cached` | `true`: JD, CV, engine và ngày kho tin không đổi → trả lại lần chấm cũ, không tính lại |
| `latency_ms` | Thời gian phía API |

- `force: true`: chấm lại dù đầu vào không đổi (nút "Chấm lại").
- Lỗi: 403 `forbidden` (không phải HR), 404 `job_not_found`, 422 `no_parsed_cvs`, 503
  `engine_warming` (kho tin đang nạp, thử lại sau vài giây), 429 `rate_limited`.

## 2. Đọc Top N + lọc: `api.hr_ranked_top` (Supabase RPC, không qua FastAPI)

```ts
const { data } = await supabase.schema("api").rpc("hr_ranked_top", {
  p_job_id: 3,
  p_top_n: 10,           // 0 = tất cả (≤ 50)
  p_min_years: 3,        // null = không lọc
  p_skills: ["python"],  // kỹ năng bắt buộc: có trong CV hoặc khớp trong gap strong/weak
  p_status: "shortlist", // new | shortlist | rejected | null
});
```

Trả về:

```json
{
  "request_id": 101, "ranked_at": "…", "engine_version": "hr-rank-v2+…",
  "ranked_total": 50, "filtered": 12, "corpus_size": 1564, "unranked_parsed": 3,
  "items": [{ "rank": 1, "cv_id": "…", "display_name": "…", "target_title": "…",
              "years_exp": 4.5, "score_h": 82.4, "k": 0.91, "m": 0.88, "e": 0.79, "x": 1,
              "explanation": "…", "review_status": "new", "review_note": null,
              "cv_skill_slugs": ["python", "sql"] }]
}
```

- `filtered` = số ứng viên qua bộ lọc (trước khi cắt N); `items` = N ứng viên đầu, theo `rank`.
- `unranked_parsed` > 0: có CV đọc xong sau lần chấm → hiện "Có X CV mới — Chấm lại"
  (`POST /match/hr-rank`; đầu vào đã đổi nên không trả bản cũ).
- `request_id: null`: JD chưa chấm lần nào.
- Lọc kỹ năng cùng quy tắc `candidateHasSkill` ở `apps/web/src/lib/hr/hr-rank.ts`.
- Đo (S6-D02): p95 phía DB 1,5–3 ms (200 JD × 5 lượt × 50 CV), cộng một vòng mạng tới Supabase
  ~87 ms → dưới 300 ms. Cách hiện tại (đọc cả `v_hr_ranked_candidates` một lần, cắt N ở client)
  cũng đạt: đổi N không gọi mạng.

`v_hr_ranked_candidates` giữ nguyên cột cũ (+ `corpus_size` ở cuối), dùng cho trang chi tiết và
xuất CSV.
