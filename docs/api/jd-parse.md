# API nhận diện JD cho HR: `POST /jd/parse` (S5-D03, US-23)

Contract cho trang tạo / sửa JD của HR (S5-T05). HR dán hoặc tải JD → API đề xuất kỹ năng **Bắt
buộc / Ưu tiên**, số năm kinh nghiệm, cấp bậc, nhóm nghề → HR chỉnh → web **tự lưu** qua Supabase.
API **không ghi DB**. Code: `src/api/jd_parse.py`, `src/ranking/jd_parse.py`. Test:
`tests/unit/test_jd_parse.py`. Đo: `scripts/bench_jd_parse.py`.

**AC "≤ 10 giây":** Tầng 1+2 không gọi mạng. Chỉ JD mà Tầng 1+2 bắt < 3 kỹ năng mới hỏi
Gemini (Tầng 3, S5-D04): p50 ~1,2 giây, hết giờ sau 6 giây thì trả kết quả Tầng 1+2; JD đã hỏi
rồi lấy từ cache (~6 ms). Trên 50 tin thật: p95 44 ms (dán), file DOCX /
PDF tối đa 122 ms. Chỉ chậm khi máy chủ Render vừa thức dậy (cold start), xem cuối trang.

## Gọi

```ts
const headers = { Authorization: `Bearer ${session.access_token}` };
// 1. Dán văn bản (200–20.000 ký tự)
fetch(`${API}/jd/parse`, { method: "POST", headers: { ...headers, "Content-Type": "application/json" },
  body: JSON.stringify({ jd_text }) });
// 2. Tải file PDF / DOCX ≤ 5 MB: multipart, KHÔNG tự đặt Content-Type
const form = new FormData(); form.set("file", file, file.name);
fetch(`${API}/jd/parse`, { method: "POST", headers, body: form });
```

Chỉ tài khoản `hr` hoặc `admin` đang hoạt động (claim `user_role` trong JWT). Seeker → 403.

## Kết quả 200

```json
{
  "source": "text",
  "filename": null,
  "title": "Backend Developer (Java)",
  "skills": [
    {"skill_id": "java", "name": "Java", "level": "required", "confidence": 0.85, "extractor": "dict",
     "evidence": {"text": "- Từ 3–5 năm kinh nghiệm phát triển backend với Java", "highlight": [48, 52]}},
    {"skill_id": "aws", "name": "AWS", "level": "preferred", "confidence": 0.9, "extractor": "dict",
     "evidence": {"text": "- Biết AWS, Redis là lợi thế", "highlight": [7, 10]}}
  ],
  "counts": {"required": 4, "preferred": 2},
  "mentioned": [{"skill_id": "kafka", "name": "Kafka"}, {"skill_id": "spring_boot", "name": "Spring Boot"}],
  "years_exp_min": 3.0,
  "years_exp_max": 5.0,
  "years_evidence": "Từ 3–5 năm kinh nghiệm phát triển backend với Java",
  "seniority": "senior",
  "seniority_method": "jd_level",
  "seniority_evidence": "Cấp bậc: Senior",
  "job_family": {"id": 1, "name": "Backend", "method": "title"},
  "work_mode": "hybrid",
  "sections": {"description": "…", "requirements": "…", "preferred": "…", "benefits": "…"},
  "section_method": "heading",
  "jd_sha256": "b67b03fb…",
  "warnings": [],
  "llm": {"status": "not_needed"},
  "parser_version": "dict-…+rules-v1-…+…",
  "latency_ms": 31.2,
  "parsed_at": "2026-12-01T10:02:11+07:00"
}
```

| Trường | Trên form |
|---|---|
| `skills[]` | Hai cột **Bắt buộc** / **Ưu tiên** (đã sắp: bắt buộc trước). HR thêm, xóa, đổi mức được |
| `skills[].evidence` | Câu JD chứa kỹ năng, `highlight` = [đầu, cuối) để tô vàng; `null` = không có câu trích |
| `skills[].confidence`, `extractor` | Độ tin cậy 0–1; `dict` từ điển + luật, `jev` mô hình mức bắt buộc/ưu tiên, **`llm` AI gợi ý thêm** (Tầng 3, S5-D04, độ tin cậy 0.6): nên hiện nhãn "AI gợi ý" để HR kiểm trước khi lưu |
| `llm` | Tầng 3 (S5-D04): `status` = `not_needed` (Tầng 1+2 đủ ≥ 3 kỹ năng) · `called` / `cache` (đã hỏi AI, `added` kỹ năng) · `unavailable` (AI lỗi / quá tải / hết giờ 6 giây: kết quả vẫn trả, chỉ thiếu gợi ý AI) · `off` (máy chủ chưa cấu hình khóa) |
| `mentioned[]` | Kỹ năng **chỉ nhắc** trong phần mô tả, không nằm ở Yêu cầu / Ưu tiên: hiện dạng gợi ý "Thêm?" |
| `years_exp_min` / `max` | Ô "Số năm kinh nghiệm". JD nêu nhiều mức ("10+ năm, trong đó 4+ năm kiến trúc") → mức lớn nhất (ứng viên phải đạt mọi mức). `0` = "không yêu cầu kinh nghiệm". `null` = JD không ghi |
| `seniority` | Ô "Cấp bậc": `intern` `fresher` `junior` `middle` `senior` `lead` `manager`; `null` = chưa suy được |
| `seniority_method` | `title` (tiêu đề) · `jd_level` (dòng "Cấp bậc: …" trong JD) · `years` (từ số năm) · `none` |
| `job_family` | Nhóm nghề (1 Backend … 8 Product / BA / Khác), `method`: `title` / `skills` / `other` |
| `work_mode` | `onsite` / `hybrid` / `remote` (JD không nói rõ → `onsite`) |
| `sections` | Nội dung đã tách theo mục, điền sẵn các ô Mô tả / Yêu cầu / Ưu tiên / Quyền lợi |
| `warnings[]` | `no_skills`, `few_skills` (≤ 3), `no_required`, `no_years`, `seniority_unknown`, `llm_added` (có kỹ năng AI gợi ý), `llm_unavailable`. Hiện `message_vi` |

## Lưu (S5-T05, web gọi Supabase bằng JWT của HR)

RLS sẵn có (0001, 0023): HR chỉ ghi / đọc JD của công ty mình, HR công ty khác không thấy.

1. `core.jobs`: `origin = 'hr'`, `org_id` = org của HR (claim `org_id`), `title`, `title_norm`
   (chữ thường, bỏ dấu), `description` / `requirements` / `preferred` / `benefits` từ `sections`
   (sau khi HR sửa), `years_exp_min`, `seniority` (`null` → `'unknown'`), `work_mode`,
   `job_family_id`, `is_draft` (Nháp = `true`; Đăng tuyển = `false`, `status = 'open'`; Đóng =
   `status = 'closed'`). Chưa có cột `years_exp_max`: ghi vào câu Yêu cầu nếu cần.
2. `core.job_skills` (mỗi kỹ năng một dòng): `job_id`, `skill_id` = **`ref.skills.id`** (API trả
   `slug`; tra `ref.skills` theo `slug`), `level` (`required` / `preferred`), `evidence`,
   `confidence`, `extractor`: giữ nguyên đề xuất → giá trị API trả (`dict` / `jev` / `llm`); HR
   thêm tay hoặc đổi mức → `'human'`.
3. Sửa JD: xóa các dòng `core.job_skills` cũ của `job_id` rồi ghi lại.

## Lỗi

| HTTP | `error` | Thông báo |
|---|---|---|
| 400 | `bad_input` | Thiếu `jd_text` / chưa chọn file |
| 401 | `unauthorized` | Phiên đăng nhập hết hạn |
| 403 | `forbidden` | Không phải HR / admin, hoặc tài khoản chờ duyệt / bị khóa |
| 413 | `file_too_large` | File JD vượt quá 5 MB |
| 422 | `jd_too_short`, `jd_too_long`, `unsupported_type`, `ocr_required`, `encrypted`, `corrupt_file`, `unreadable_text`, `empty_file` | Dùng `message_vi` |
| 429 | `rate_limited` | Chung giới hạn 20 lượt / phút với `/match/*` |

## Cấu hình

Không cần migration, không cần `MATCHER_DATABASE_URL` (chạy được cả khi kho tin đang nạp). Bộ gắn
kỹ năng (~190 MB RAM) nạp ở lượt gọi đầu tiên (thêm ~1,3 giây), không nạp lúc khởi động để giữ RAM
dưới 512 MB của Render. Header `Server-Timing`: `file`, `parse`, `total`.

**Cold start:** nếu dịch vụ Render ở gói miễn phí (ngủ sau 15 phút không có request), lượt đầu
sau đó phải chờ máy khởi động (có thể > 10 giây). Demo: mở `/health` trước 1 phút, hoặc bật ping
giữ máy thức.
