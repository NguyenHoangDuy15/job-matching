# API chấm độ khớp với một JD: `POST /match/single-jd` (S5-D01, US-20)

Contract cho trang "Chấm độ khớp" (S5-H01 trang nhập đã làm, S5-H02 báo cáo điểm, S5-H03 bảng kỹ
năng, S5-H04 nối API thật). Code: `src/api/match_single.py`, `src/ranking/single.py`. Test:
`tests/unit/test_single_jd.py`.

**Cùng thang 0–100 với Top N.** Chọn một tin có trên JobMatch thì điểm **bằng đúng** điểm của tin
đó ở trang Việc phù hợp (cùng CV, cùng thời điểm kho tin). JD dán / tải file được chấm theo cùng
công thức, K và E tính phân vị **so với toàn kho tin đang mở**.

## Gọi (3 cách, body `toSingleJdBody` trong `apps/web/src/lib/match-jd.ts`)

```ts
const headers = { Authorization: `Bearer ${session.access_token}` };
// 1. Tin có trên JobMatch
fetch(`${API}/match/single-jd`, { method: "POST", headers: { ...headers, "Content-Type": "application/json" },
  body: JSON.stringify({ cv_id, job_public_id }) });
// 2. Dán văn bản (200–20.000 ký tự)
fetch(`${API}/match/single-jd`, { method: "POST", headers: { ...headers, "Content-Type": "application/json" },
  body: JSON.stringify({ cv_id, jd_text }) });
// 3. Tải file PDF / DOCX ≤ 5 MB: multipart, KHÔNG tự đặt Content-Type
const form = new FormData(); form.set("cv_id", cv_id); form.set("file", file, file.name);
fetch(`${API}/match/single-jd`, { method: "POST", headers, body: form });
```

Gửi đúng **một** trong `job_public_id`, `jd_text`, `file`.

## Kết quả 200

```json
{
  "request_id": 123,
  "cv_id": "2f0c…",
  "source": "job",
  "job": {"public_id": "6b1e…", "origin": "crawled", "title": "Backend Developer (Java)",
          "company": "Công ty C", "provinces": ["Hà Nội"], "work_mode": "hybrid",
          "seniority": "middle", "years_exp_min": 2, "valid_through": "2026-12-12",
          "apply_url": "https://…", "in_corpus": true},
  "score": 79.7,
  "components": {"K": 0.82, "M": 0.71, "E": 0.88, "X": null},
  "weights_used": {"K": 0.2778, "M": 0.3889, "E": 0.3333},
  "explanation": "Khớp 4/5 kỹ năng bắt buộc · 2/4 kỹ năng ưu tiên · tin không ghi số năm kinh nghiệm · …",
  "skills_matched": [{"skill_id": "java", "skill": "Java", "level": "required", "via": null,
                      "relation": "exact", "evidence": "strong"}],
  "skills_missing": [{"skill_id": "kafka", "skill": "Kafka", "level": "required"}],
  "gap": {
    "family": {"id": 1, "name": "Backend"},
    "counts": {"missing": 1, "weak": 1, "strong": 1},
    "items": [
      {"skill_id": "kafka", "skill": "Kafka", "level": "required", "group": "missing",
       "relation": null, "via": null, "via_skill": null, "evidence": null, "credit": 0,
       "jd_snippet": {"text": "…xây dựng hệ thống xử lý sự kiện với Kafka hoặc RabbitMQ…", "highlight": [37, 42]},
       "cv_snippet": null, "cv_section": null, "cv_section_vi": null,
       "market_share": {"share": 0.236, "volume": 33, "n_open": 140, "family_id": 1, "family": "Backend",
                        "week": "2026-11-30", "family_fallback": false},
       "action": "Đã dùng thật? Thêm vào Hồ sơ CV (nhãn Tự thêm)."},
      {"skill_id": "docker", "skill": "Docker", "level": "required", "group": "weak",
       "relation": "exact", "evidence": "listed", "credit": 0.7,
       "jd_snippet": {"text": "Đóng gói và triển khai dịch vụ bằng Docker", "highlight": [36, 42]},
       "cv_snippet": {"text": "Kỹ năng: Java, Spring, Docker, Git", "highlight": [23, 29]},
       "cv_section": "skills", "cv_section_vi": "Kỹ năng", "market_share": {"share": 0.35, "...": "…"},
       "action": "Thêm 1 câu vào Kinh nghiệm/Dự án để thành \"có bằng chứng\"."},
      {"skill_id": "java", "skill": "Java", "level": "required", "group": "strong", "relation": "exact",
       "evidence": "strong", "jd_snippet": {"…": "…"}, "cv_snippet": {"…": "…"},
       "cv_section": "experience", "cv_section_vi": "Kinh nghiệm", "action": null}
    ],
    "missing": [{"skill_id": "kafka", "skill": "Kafka", "level": "required",
                 "jd_snippet": "…xây dựng hệ thống xử lý sự kiện với Kafka hoặc RabbitMQ…",
                 "cv_snippet": null, "cv_section": null, "market_share": 0.236, "market_family": "Backend"}],
    "weak": [{"skill_id": "docker", "skill": "Docker", "level": "required", "via": null,
              "relation": "exact", "evidence": "listed", "jd_snippet": "Đóng gói và triển khai dịch vụ bằng Docker",
              "cv_snippet": "Kỹ năng: Java, Spring, Docker, Git", "cv_section": "skills",
              "market_share": 0.35, "market_family": "Backend"}],
    "strong": [{"skill_id": "java", "…": "…"}]
  },
  "warnings": [{"code": "components_dropped", "missing": ["X"],
                "message_vi": "Điểm chỉ dựa trên 3/4 thành phần, trọng số đã chia lại (tổng vẫn bằng 1)."}],
  "engine_version": "ranker-v1.3",
  "corpus_size": 1624,
  "latency_ms": 640,
  "scored_at": "2026-11-30T15:02:11+07:00",
  "note": "Điểm là mức phù hợp theo công thức, không phải xác suất trúng tuyển."
}
```

| Trường | Ý nghĩa trên UI |
|---|---|
| `source` | `job` (chọn tin) · `text` (dán) · `file` (tải file) |
| `job.in_corpus` | `true`: tin đang mở trong kho, điểm bằng Top N. `false`: JD dán / file / tin đã đóng |
| `job.origin` | `user_paste`: JD người dùng dán, **không** hiện Lưu việc, Xem tin, Ứng tuyển |
| `score`, `components`, `weights_used`, `explanation`, `skills_*` | Như `/match/jobs` |
| `gap.items[]` | Bảng kỹ năng (S5-D02, US-21), **đã sắp**: `missing` → `weak` → `strong`; trong mỗi nhóm bắt buộc trước, rồi % thị trường giảm dần. Hiện đúng thứ tự trả về |
| `items[].group` | `missing` **CV chưa thể hiện** (không dùng chữ "không biết") · `weak` có nhưng chưa thể hiện rõ: chỉ liệt kê, tự thêm, hoặc chỉ khớp qua kỹ năng cha / anh em · `strong` có bằng chứng trong kinh nghiệm / dự án |
| `items[].via_skill` | Khớp qua kỹ năng liên quan của CV: hiện "Hibernate (qua Spring Data JPA)". Đoạn trích CV là của kỹ năng này |
| `items[].jd_snippet`, `cv_snippet` | Đoạn trích song song (≤ 160 ký tự, "…" khi cắt). `highlight` = [đầu, cuối) của tên kỹ năng trong `text` để tô vàng; `null` = không tô. `cv_snippet = null`: "Không thấy trong CV" (hoặc kỹ năng tự thêm, không có câu trích) |
| `items[].cv_section_vi` | Mục CV chứa câu trích: Kinh nghiệm, Dự án, Kỹ năng, Giới thiệu… |
| `items[].market_share` | % tin đang mở **trong nhóm nghề của tin** yêu cầu kỹ năng (`mart.skill_weekly`, tuần mới nhất). Rê chuột: `volume`/`n_open` tin, tuần `week`. `family_fallback = true`: nhóm nghề quá ít tin (< 20) hoặc JD dán không rõ nhóm → số của **mọi nhóm nghề**, ghi rõ trên UI. `null`: chưa có số liệu |
| `items[].action` | Việc nên làm ở cột "Làm gì tiếp"; `null` với kỹ năng đã có bằng chứng |
| `gap.family` | Nhóm nghề dùng tính % (0 = mọi nhóm nghề) |
| `gap.missing / weak / strong` | **Dạng phẳng cho web S5-H03** (`lib/skill-gap.ts`, tên trường Thịnh chốt 01/12): cùng các dòng của `items`, cùng thứ tự. `jd_snippet` / `cv_snippet` là chuỗi, `cv_section` (`experience`, `projects`, `skills`…), `market_share` là số 0–1, `market_family` = tên nhóm nghề (`null` = số của mọi nhóm nghề), `via` = **tên** kỹ năng CV dùng để khớp. Cần vị trí tô vàng / `action` / số tin thì đọc `items` |
| `warnings[]` | `no_skills` (AC US-20: "Không đủ thông tin kỹ năng"), `few_skills` (≤ 3 kỹ năng), `short_jd`, `components_dropped`, `cv_not_confirmed`, `job_closed`. Hiện `message_vi` |
| `request_id` | Id lượt chấm (`app.match_requests`, `kind = seeker_single`), cho đường dẫn `/cham-do-khop/{request_id}`. `null` nếu ghi lịch sử lỗi (kết quả vẫn dùng được) |

Đọc lại một lượt đã chấm (F5, mở từ lịch sử): RPC Supabase `api.get_single_match(p_request_id)`
bằng JWT người dùng, trả `score`, `components`, `gap`, `explanation`, `job` (văn bản JD dán chỉ trả
cho chính người dán). Người khác gọi → `null`.

## Lỗi

| HTTP | `error` | Thông báo |
|---|---|---|
| 400 | `bad_input` | `message_vi` (thiếu cv_id, gửi 0 hoặc nhiều cách nhập) |
| 401 | `unauthorized` | Phiên đăng nhập hết hạn, hãy đăng nhập lại. |
| 404 | `cv_not_found`, `job_not_found` | Không tìm thấy CV / tin. |
| 409 | `cv_not_parsed` | CV chưa đọc xong, hãy đợi rồi thử lại. |
| 413 | `file_too_large` | File JD vượt quá 5 MB. |
| 422 | `jd_too_short`, `jd_too_long`, `unsupported_type`, `ocr_required`, `encrypted`, `corrupt_file`, `unreadable_text`, `empty_file` | Dùng `message_vi` |
| 429 | `rate_limited` | Dùng chung giới hạn 20 lượt / phút với `/match/jobs` |
| 502 | `supabase_error` | Có lỗi hệ thống, hãy thử lại. |
| 503 | `engine_warming`, `matcher_not_configured` | Như `/match/jobs` |

## Tầng 3 (S5-D04)

JD dán / tải file đi qua cùng phễu gắn kỹ năng với `/jd/parse`: nếu Tầng 1+2 bắt < 3 kỹ năng
bắt buộc/ưu tiên thì hỏi Gemini (≤ 6 giây, có cache); kỹ năng AI thêm được tính vào điểm và bảng
kỹ năng như kỹ năng từ điển. Lỗi AI không làm hỏng lượt chấm.

## Riêng tư

JD dán / tải file lưu thành tin `core.jobs.origin = 'user_paste'` của chính người dán (RLS: chỉ
người đó đọc được). Kho Top N (role `matcher_ro`), trang Việc làm, bước gắn kỹ năng và vector đều
chỉ lấy `origin = 'crawled'`, nên JD dán không bao giờ lộ cho người khác. Dán lại đúng nội dung
(cùng sha256) dùng lại tin cũ.

## Cấu hình

Cần migration `db/migrations/0022_single_jd_match.sql` và `0025_skill_gap.sql` (thiếu 0025: `market_share = null`, `cv_snippet = null`) (RPC `api.save_single_match`,
`api.get_single_match`); thiếu thì API vẫn trả kết quả, `request_id = null`. Dùng chung
`MATCHER_DATABASE_URL`, khóa Workers AI với `/match/jobs`. Header `Server-Timing`: `file`,
`cv_read`, `signals`, `jd_prepare`, `jd_score`, `save`, `total`.
