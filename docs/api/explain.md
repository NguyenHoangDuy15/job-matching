# POST /explain — giải thích AI cho một dòng kết quả (S7-D02, US-30)

Viết 2–3 câu "vì sao hợp + nên bổ sung gì" cho **một dòng kết quả đã lưu**: thẻ Top N, kết quả Chấm
độ khớp 1 JD, hoặc một ứng viên trong bảng xếp hạng HR. Câu được kiểm tra không bịa kỹ năng
(`src/explain/guard.py`, S7-D01) trước khi trả.

Cần migration `0043_explain_cache.sql` trên Supabase.

## Request

```http
POST /explain
Authorization: Bearer <JWT Supabase của người dùng>
Content-Type: application/json

{"request_id": 77, "rank": 1}
```

| Trường | Lấy ở đâu |
|---|---|
| `request_id` | Top N: `MatchResponse.request_id` · Chấm 1 JD: `request_id` của kết quả (mới hoặc mở lại) · HR: `ranking.request_id` |
| `rank` | Top N: `results[i].rank` · Chấm 1 JD: `1` · HR: `ranking.rank` |

`request_id` là `null` (ghi lịch sử lỗi) thì **không** gọi và ẩn nút.

Người dùng không gửi bảng kỹ năng: API đọc kết quả đã lưu bằng chính JWT đó (RPC
`api.get_explain_input` kiểm quyền), nên không xem được giải thích cho kết quả của người khác.

## Response 200

```json
{
  "request_id": 77,
  "rank": 1,
  "audience": "seeker",
  "fit": "Bạn có 5 năm kinh nghiệm, đủ mức 3 năm tin yêu cầu, và CV có bằng chứng dùng Python.",
  "improve": "SQL mới chỉ được liệt kê, nên ghi rõ vào Kinh nghiệm; Apache Spark là kỹ năng bắt buộc mà CV chưa thể hiện.",
  "text": "<fit> <improve>",
  "source": "llm",
  "reason": null,
  "model": "gemini-3.5-flash-lite",
  "prompt_version": "explain-v5",
  "cached": false,
  "cache": null
}
```

| Trường | Nghĩa |
|---|---|
| `audience` | `seeker` (xưng "bạn", khuyên sửa CV) hoặc `hr` (gọi "ứng viên", gợi ý hỏi thêm khi phỏng vấn). Do loại kết quả quyết định: lượt HR xếp hạng → `hr`. |
| `fit`, `improve` | Hiện thành 2 đoạn: vì sao hợp / nên bổ sung (HR: nên hỏi thêm). |
| `source` | `llm` (vừa viết) · `cache` (đã viết trước đó) · `template` (câu mẫu ghép từ bảng kỹ năng). |
| `reason` | Chỉ khi `template`: `busy` (hết lượt gọi AI, thử lại sau 1 phút) · `no_key` · `no_skills` (tin không có kỹ năng bắt buộc/ưu tiên) · `rejected` (câu AI không qua kiểm tra) · `llm_error`. |
| `cache` | `memory` (RAM server, lần 2 của cùng người) · `db` (bảng `app.explanations`) · `null`. |

Gợi ý giao diện: `source = template` thì đổi nhãn "AI viết…" thành "Tóm tắt tự động"; `reason = busy`
có thể hiện nút "Thử lại" để lấy câu AI.

Header `Server-Timing`: `lru` (trúng RAM), `rpc`, `explain`, `total` (ms).

## Lỗi

| HTTP | `error` | Khi nào |
|---|---|---|
| 401 | `unauthorized` | Không có / sai JWT |
| 403 | `forbidden` | Tài khoản chưa hoạt động / bị khóa, hoặc Supabase từ chối |
| 404 | `not_found` | Kết quả không tồn tại, của người khác, hoặc CV / tin đã xóa |
| 409 | `no_gap` | Kết quả cũ chưa có bảng kỹ năng |
| 422 | — | `request_id ≤ 0`, `rank` ngoài 1–200 |
| 429 | `rate_limited` | Quá 60 lượt / phút / người |
| 502 | `supabase_error` | Không đọc được kết quả |

Lỗi của route (404, 409, 429, 502, 403 do Supabase) có `message_vi` để hiện thẳng.

## Giới hạn và cache

- Lượt gọi AI mới: mỗi người 10 / phút, cả server 12 / phút (gói Gemini miễn phí 15). Vượt → câu
  mẫu, `reason: busy`. Lượt trúng cache không tính.
- Cache 2 tầng: RAM theo (người dùng, request_id, rank), 1 giờ; `app.explanations` theo (CV, tin,
  model, audience, bảng kỹ năng). Sửa kỹ năng trong hồ sơ → bảng đổi → viết câu mới. Xóa CV → cache
  của CV đó bị xóa (trigger 0008).
- Câu mẫu không vào cache: lần sau còn cơ hội có câu AI.

## "Giải thích này sai" — RPC trên Supabase (web gọi thẳng)

```ts
const { data, error } = await supabase.schema("api").rpc("report_explanation", {
  p_request_id: 77,
  p_rank: 1,
  p_text: explanation.text,                       // câu đang hiện, ≤ 1000 ký tự
  p_meta: { source, model, prompt_version },      // từ response /explain; khóa khác bị bỏ
  p_comment: "Tôi có dùng Spark ở dự án X",       // tùy chọn, ≤ 500 ký tự
});
// data = {status: "saved"} lần đầu, {status: "updated"} nếu đã báo dòng này rồi
```

Cùng quyền như `/explain` (chủ kết quả, hoặc HR của công ty sở hữu tin); người khác → lỗi `P0002`.
Mỗi người một dòng cho mỗi kết quả (`app.feedback`, `kind = 'explanation_wrong'`); bấm lại chỉ cập
nhật. Admin đọc bảng `app.feedback` để sửa prompt (S7-D06).
