# JobMatch – Team 5

Hệ thống gợi ý việc làm IT hai chiều cho thị trường Việt Nam:

- **Người tìm việc** xem tin tuyển dụng thật (ITviec, VietnamWorks, TopCV) đã chuẩn hóa tỉnh, lương, kỹ năng **bắt buộc / ưu tiên**. Họ tải CV lên để nhận **Top N việc phù hợp** hoặc **chấm độ khớp với một JD**, kèm kỹ năng còn thiếu và giải thích AI.
- **Nhà tuyển dụng (HR)** đăng JD (hệ thống đọc JD và gợi ý kỹ năng), tải lô CV ứng viên và nhận danh sách **xếp hạng ứng viên** cho từng tin.
- **Quản trị viên** duyệt HR, quản lý người dùng, nguồn crawl và hàng đợi tin nghi trùng.

Kết quả giải thích được và được đo trên bộ nhãn riêng: F1 gắn kỹ năng 0,832, nDCG@10 xếp hạng 0,838 (ranker-v1.3), 0 kỹ năng bịa trong giải thích AI. Chi tiết: [`docs/eval/bao_cao_danh_gia_cuoi.md`](docs/eval/bao_cao_danh_gia_cuoi.md).

| Thành viên        | Vai trò                         |
| ----------------- | ------------------------------- |
| Nguyễn Hoàng Duy  | Tech lead, Ranking, Backend API |
| Đào Việt Tùng     | Data, Retrieval                 |
| Nguyễn Xuân Thịnh | Đánh giá, UI, QA, DevOps        |

Kế hoạch 8 sprint: issue trên GitHub theo milestone S1–S8 (story `US-xx` / `EN-xx`, task `Sx-Tyy/Dyy/Hyy`); file backlog gốc nằm ở ổ chung của nhóm.

## Kiến trúc tổng thể

Toàn bộ hệ thống chạy trên gói miễn phí, không cần thẻ thanh toán: web trên Cloudflare Workers, API trên Render, dữ liệu trên Supabase, mọi việc chạy theo lịch trên GitHub Actions.

```mermaid
flowchart LR
    U(["Người tìm việc · HR · Admin<br/>trình duyệt"])

    subgraph CF["Cloudflare"]
        WEB["Web Next.js 16<br/>apps/web · Workers (OpenNext)"]
        TS["Turnstile<br/>chống bot ở đăng ký"]
        WAI["Workers AI<br/>bge-m3 · vector 1024 chiều"]
    end

    subgraph RD["Render (Docker từ GHCR)"]
        API["API FastAPI · src/api<br/>/match/jobs · /match/single-jd<br/>/match/hr-rank · /explain<br/>/cv/parse · /jd/parse · /hr/cv-batches"]
        IDX[("Kho tin trong RAM<br/>BM25 + vector + kỹ năng<br/>làm mới mỗi giờ")]
    end

    subgraph SB["Supabase"]
        AUTH["Auth<br/>email + Google, 3 vai trò"]
        PG[("Postgres 16 + pgvector<br/>ref · raw · core · app · ops · api<br/>RLS mọi bảng app.*")]
        ST[("Storage<br/>bucket cvs")]
        Q[["pgmq<br/>cv_parse · cv_delete"]]
    end

    GEM["Google Gemini<br/>Flash-Lite"]

    subgraph GH["GitHub Actions"]
        CRAWL["crawl-daily 02:00<br/>ITviec · VietnamWorks"]
        TOPCV["topcv-self-hosted<br/>runner Windows, 2 giờ/lần"]
        POST["post-ingest 3 giờ/lần<br/>gắn kỹ năng + vector tin mới"]
        CVW["cv-parse-worker<br/>lô CV của HR"]
        CLEAN["cv-cleanup-daily<br/>xóa CV ứng viên quá 30 ngày"]
        IMG["cv-api-image<br/>build image → GHCR"]
        WARM["cv-api-keepwarm<br/>gọi /health 10 phút/lần"]
    end

    SRC[["ITviec · VietnamWorks · TopCV<br/>nguồn được phép trong config/sources.yaml"]]

    U --> WEB
    WEB -- "JWT người dùng<br/>đọc view / RPC schema api" --> PG
    WEB --> AUTH
    WEB -- "tải CV" --> ST
    WEB -- "JWT người dùng" --> API
    API -- "RPC bằng JWT người dùng<br/>(RLS chặn dữ liệu người khác)" --> PG
    API -- "role matcher_ro, chỉ đọc<br/>dựng kho tin" --> PG
    API --- IDX
    API -- "vector CV" --> WAI
    API -- "Tầng 3 kỹ năng JD,<br/>giải thích AI" --> GEM
    API -- "đọc file CV" --> ST
    SRC --> CRAWL & TOPCV
    CRAWL & TOPCV -- "chuẩn hóa, khử trùng, ghi" --> PG
    POST -- "kỹ năng + mức, Tầng 3" --> GEM
    POST -- "vector đoạn JD" --> WAI
    POST --> PG
    API -- "kích hoạt khi HR tải lô" --> CVW
    CVW --> Q
    CVW --> ST
    CLEAN --> Q
    IMG -. "deploy" .-> API
    WARM -.-> API
```

| Thành phần | Chạy ở | Mã nguồn | Tài liệu |
|---|---|---|---|
| Web (3 vai trò, trang admin) | Cloudflare Workers | `apps/web/` | `apps/web/README.md` |
| API matching, đọc CV / JD, giải thích | Render Free (0,1 CPU, ngủ sau 15 phút) | `src/api/`, `Dockerfile` | `docs/deploy/cv-api.md`, `docs/api/*.md` |
| Cơ sở dữ liệu, đăng nhập, file CV | Supabase | `db/migrations/0001–0048`, `db/seed/` | `db/tests/rls_test.sql`, `rls_matrix_test.sql` |
| Crawl + chuẩn hóa + khử trùng | GitHub Actions, runner Windows (TopCV) | `src/ingestion/` | `docs/architecture/ingestion.md`, `docs/runbook/dedup.md` |
| Gắn kỹ năng + mức, vector tin | GitHub Actions (`post-ingest`) | `src/skillkit/`, `src/embedding/` | `docs/adr/004-embedding.md` |
| Đọc lô CV của HR, dọn CV quá hạn | GitHub Actions + pgmq | `src/batch/`, `scripts/run_cv_*_worker.py` | `docs/deploy/cv-parse-worker.md`, `cv-cleanup.md` |

Lý do chọn stack (bỏ Airflow, dbt, MinIO; chuyển Cloud Run sang GitHub Actions và Render vì không có thẻ thanh toán): `docs/adr/003-stack.md`, `docs/deploy/crawl-job.md`.

### Chấm điểm và giải thích

```mermaid
flowchart TD
    CV["CV PDF / DOCX"] --> P["src/cvparser<br/>trích văn bản, che PII<br/>(họ tên, email, SĐT, địa chỉ)"]
    P --> PR["Hồ sơ CV: chức danh, số năm KN,<br/>kỹ năng + mức bằng chứng<br/>strong · listed · user_added"]
    PR -- "người dùng xác nhận / sửa" --> PR
    PR --> K["K · từ khóa<br/>BM25 trên mọi tin mở<br/>→ phân vị toàn kho"]
    PR --> E["E · ngữ nghĩa<br/>bge-m3 đoạn CV ↔ đoạn JD<br/>→ phân vị toàn kho"]
    PR --> M["M · khớp kỹ năng<br/>bắt buộc ×2, ưu tiên ×1<br/>theo cây kỹ năng + bằng chứng"]
    PR --> X["X · kinh nghiệm<br/>năm CV / năm tin yêu cầu"]
    K & E & X --> H["H = 100 × Σ wᵢ · điểmᵢ<br/>trọng số: config/ranker_config.yaml<br/>thiếu thành phần → chia lại trọng số"]
    M -. "hiện kỹ năng khớp / thiếu" .-> GAP
    H --> TOP["Top N · Chấm 1 JD · HR xếp hạng<br/>cùng hàm score_job → cùng điểm"]
    TOP --> GAP["Khoảng cách kỹ năng<br/>khớp · chưa thể hiện rõ · thiếu<br/>+ kỹ năng thị trường hay hỏi"]
    GAP --> EX["Giải thích AI (Gemini)<br/>chỉ nhận bảng bằng chứng, không có văn bản CV"]
    EX --> G{"Guard<br/>kỹ năng ngoài bảng?<br/>khai sai mức? lời khuyên sai?"}
    G -- "đạt" --> OUT["Hiển thị + cache app.explanations"]
    G -- "vi phạm: thử lại 1 lần,<br/>vẫn sai → mẫu cứng" --> OUT
```

- Kỹ năng của JD qua 3 tầng: **từ điển** 402 kỹ năng (`config/skills.yaml`, có luật cho từ nhập nhằng như Go, R, C) → **luật + Tầng 2** quyết mức bắt buộc / ưu tiên → **Tầng 3 LLM** chỉ chạy khi JD có dưới 3 kỹ năng (bằng chứng phải là câu có trong JD).
- Trọng số chọn bằng grid search trên nửa dev của 620 cặp CV–JD gán nhãn (EN-04, EN-06), báo trên nửa test: `reports/en06_weights.md`.
- Một tin chỉ chấm theo dữ liệu đã lưu; API không nhận bảng điểm từ trình duyệt, nên người dùng không xin được giải thích cho CV của người khác.

### Bảo mật và quyền

- **RLS trên mọi bảng `app.*`**: người tìm việc chỉ thấy CV của mình; HR chỉ thấy tin và ứng viên của công ty mình; ma trận 6 vai trò được kiểm trong CI (job `rls`).
- **API không giữ khóa bí mật của Supabase**: không có `service_role`. Dữ liệu người dùng đọc / ghi bằng JWT của chính người đó; kho tin đọc bằng role `matcher_ro` chỉ đọc (được ghi riêng cache giải thích và nhật ký dùng LLM).
- **CV**: che PII trước khi lưu văn bản và trước khi gọi LLM; CV ứng viên do HR tải tự xóa sau 30 ngày (trừ khi HR bật "Giữ lại").
- **Chống lạm dụng**: Turnstile ở đăng ký người tìm việc và HR; mỗi người tối đa 20 lượt chấm và 10 lượt đọc CV / JD / giải thích mỗi phút, đếm chung giữa các instance qua `api.rate_limit_hit` (`ops.rate_limits`).
- Secret chỉ nằm trong `.env` (máy), GitHub Secrets và Render; CI chạy `gitleaks` mỗi PR.

### Lược đồ dữ liệu

| Schema | Nội dung |
|---|---|
| `ref` | 34 tỉnh (sau sáp nhập 2025), nhóm nghề, cây kỹ năng, tỷ giá |
| `raw` | Bản gốc từng lượt crawl |
| `core` | `jobs`, `job_sources`, `job_skills` (mức + bằng chứng), `job_chunks` (vector), `companies` |
| `app` | Hồ sơ, CV, kỹ năng CV, lượt chấm và kết quả, việc đã lưu, ứng viên HR, giải thích, góp ý |
| `ops` | Lượt crawl, số đo API, dùng LLM + cache, rate limit, hàng đợi khử trùng |
| `api` | View và RPC cho web (chỉ schema này mở qua PostgREST) |

## Tài liệu

| Chủ đề | File |
|---|---|
| Đánh giá (F1, nDCG@10, P@10, độ trễ, chi phí) | `docs/eval/bao_cao_danh_gia_cuoi.md` (bản trước: `bao_cao_danh_gia_v2.md`) |
| Hợp đồng API | `docs/api/` (Top N, chấm 1 JD, HR xếp hạng, đọc JD, giải thích) |
| Triển khai từng thành phần | `docs/deploy/` |
| Luồng thu thập tin, khử trùng | `docs/architecture/ingestion.md`, `docs/runbook/dedup.md` |
| Quyết định kiến trúc | `docs/adr/` |
| Quyền dùng nguồn dữ liệu | `docs/data_sources.md` |
| Kiểm thử thủ công, UAT | `docs/qa/` |
| Báo cáo từng task | `reports/` |

## Bắt đầu

Cần **Python 3.11**, **uv**, **Docker** (cho DB thử), **Node 20+** (chỉ khi làm web).

```bash
uv sync
cp .env.example .env          # điền DATABASE_URL; KHÔNG commit .env
uv run pytest                 # unit test; test cần DB tự bỏ qua
```

Giao diện web: `cd apps/web && npm install && npm run dev` (chi tiết trong `apps/web/README.md`).

API ở máy: `uv run uvicorn api.main:app --app-dir src --reload` (biến môi trường trong `docs/deploy/cv-api.md`).

### Dựng DB thử ở máy

DB thật là Supabase. Trên Postgres thường cần giả lập `auth`, `storage` và các role của Supabase trước, rồi chạy mọi migration theo thứ tự tên file, sau đó seed (giống job `rls` của CI):

```bash
docker compose up -d db
psql "$DATABASE_URL" -f db/tests/supabase_ci_bootstrap.sql   # chỉ khi không phải Supabase
for f in db/migrations/*.sql; do psql -v ON_ERROR_STOP=1 "$DATABASE_URL" -f "$f"; done
for f in db/seed/*.sql;       do psql -v ON_ERROR_STOP=1 "$DATABASE_URL" -f "$f"; done
psql "$DATABASE_URL" -f db/tests/rls_test.sql                # kiểm phân quyền
```

Migration và seed đều chạy lại được nhiều lần. Nếu `DATABASE_URL` có dạng `postgresql+psycopg://…` thì bỏ `+psycopg` khi dùng với `psql`.

Chạy cả test cần DB (luôn dùng DB thử, **không** dùng Supabase production):

```bash
TEST_DATABASE_URL=postgresql://app:change_me@localhost:5432/jobs uv run pytest
```

## Luồng dữ liệu tin tuyển dụng

```bash
# Crawl: ① cập nhật tỷ giá, ② crawl + chuẩn hóa tỉnh/lương/section và ghi DB,
# ③ gắn kỹ năng + mức cho tin mới/đổi và tin gắn bằng từ điển cũ (--skip-skills để bỏ)
uv run python scripts/crawl.py run --source itviec --max-jobs 50
uv run python scripts/crawl.py run --source itviec --dry-run       # không ghi DB, ghi data/raw/crawl
uv run python scripts/crawl.py probe --source vietnamworks         # kiểm cấu hình nguồn

# Nạp file JSONL có sẵn (cũng tự chạy ③ gắn kỹ năng + ④ vector hóa như crawl)
uv run python scripts/load_jsonl.py <file.jsonl> --source topcv

# ③ + ④ cho MỌI tin đang mở còn thiếu, bất kể tin vào từ nguồn nào (crawl, TopCV sync, JSONL…).
# Từ điển config/skills.yaml đổi mà ref.skills chưa theo kịp thì tự nạp lại seed trước.
# Workflow post-ingest chạy lệnh này mỗi 3 giờ và ngay sau khi merge thay đổi từ điển.
uv run python scripts/postprocess.py [--skip-embed]

# Bảo trì
uv run python scripts/update_fx.py [--dry-run]       # cập nhật tỷ giá + tính lại lương tin ngoại tệ
uv run python scripts/split_sections.py [--apply]    # tách lại 4 section từ core.jobs.jd_text
uv run python scripts/label_skills.py [--apply] [--stale]   # gắn kỹ năng + mức, ghi core.job_skills
uv run python scripts/label_skills.py --report       # % tin mở có thẻ kỹ năng (mục tiêu ≥ 90%)
uv run python scripts/dedup_exact.py [--apply]       # gộp tin trùng chính xác giữa các nguồn (S3-T03)
uv run python scripts/dedup_near.py [--apply]        # gần trùng: trùng chức danh + ≥ 0,45 gộp, khác chức danh ≥ 0,70 chờ admin (S3-T04, S3-T05)
uv run python scripts/eval_dedup.py sample|score     # lấy mẫu cặp, đo precision/recall, thử ngưỡng (S3-T05)
uv run python scripts/check_job_skills.py [--score]  # lấy 20 tin để kiểm tay / chấm
uv run python scripts/check_job_skills.py --merge <file_người_1.csv> <file_người_2.csv> --score   # gộp phần từng người rồi chấm
```

Chạy tự động 02:00 mỗi đêm bằng GitHub Actions (S2-T05, `.github/workflows/crawl-daily.yml`); cài secret, chạy tay và nghiệm thu: `docs/deploy/crawl-job.md`.

Khử trùng (luật trùng chính xác / gần trùng, câu SQL kiểm tra): `docs/runbook/dedup.md`.

TopCV dùng self-hosted Windows runner để giữ SQLite/profile cục bộ và tránh chạy từ IP cloud. Workflow,
bootstrap checkpoint, secret và cách bật/tắt lịch nằm tại `docs/deploy/topcv-self-hosted.md`.

Chỉ crawl các nguồn đã được phép trong `config/sources.yaml`, tuân thủ `docs/data_sources.md`. Gặp 403, 429 hoặc trang chống bot thì dừng, không tìm cách vượt.

## Từ điển kỹ năng

`config/skills.yaml` là **nguồn duy nhất**. Sau khi sửa file này:

```bash
PYTHONPATH=src uv run python scripts/build_skill_seed.py   # sinh lại db/seed/seed_skills.sql
uv run pytest tests/unit/test_skill_seed.py                # CI báo đỏ nếu SQL lệch YAML
```

- **Cấu trúc:** level 1 là nhóm, khớp `ref.skill_categories`. Level 2 là kỹ năng. Level 3 là framework/công cụ con, ghi vào `ref.skills.parent_id`.
- **So khớp giữ dấu tiếng Việt**, để "gõ" không thành "go".
- **Từ nhập nhằng** ("Go", "R", "C", "AI", "React"...) khai báo `ambiguous`, `context` và `rule` ngay trong YAML. Ví dụ: chỉ nhận "Go" viết hoa khi có ngữ cảnh lập trình; loại "go live", "R&D", "hạng C"; "lương Net" không ra .NET.

## Mức kỹ năng: bắt buộc / ưu tiên (S2-D04)

Mỗi lần kỹ năng xuất hiện trong JD đi qua các bước sau:

1. **Từ điển** (`SkillMatcher`) tìm kỹ năng.
2. **Luật** (`config/skill_levels.yaml`) xét section theo heading gốc và cue trong câu: "ưu tiên", "là lợi thế", "a plus", "không bắt buộc", "tối thiểu", "must"... Câu trộn hai mức được xét theo từng vế: "Thành thạo Java, ưu tiên biết Kotlin".
3. **Tầng 2 "JEV-local"** (TF-IDF n-gram ký tự + Logistic Regression) chỉ quyết các ca luật không chắc.
4. **Gộp:** mỗi (tin, kỹ năng) giữ một dòng trong `core.job_skills`.

Kỹ năng chỉ được nhắc trong Mô tả công việc, không có cue, ghi là `mentioned`. Kỹ năng trong Quyền lợi bị bỏ.

```bash
uv run python scripts/make_silver.py                # nhãn yếu từ VietJobs, trừ 50 JD gold
uv run python scripts/train_tier2.py                # train → models/jev_local_v1.joblib
uv run python scripts/evaluate_levels.py template   # file gán tay data/eval/gold_mentions_TEMPLATE.csv
uv run python scripts/evaluate_levels.py score      # chấm trên data/eval/gold_mentions.csv
```

- **Model** không lên git. Train lại cho ra cùng model, vì seed cố định và `uv.lock` ghim scikit-learn. Chưa có file model thì pipeline chỉ dùng luật.
- **Thêm cue:** sửa `config/skill_levels.yaml` rồi thêm ca vào `tests/unit/test_levels_rules.py`.
- **`extractor`:** `dict` là luật quyết, `jev` là Tầng 2 quyết, `human` là sửa tay. Chạy lại pipeline không ghi đè và không xóa dòng `human`.
- **`--stale`** chỉ gắn tin chưa có kỹ năng hoặc gắn bằng phiên bản cũ. `model_version` chứa mã băm của `skills.yaml` và `skill_levels.yaml`, nên sửa từ điển hay cue thì lần chạy sau tự gắn lại.
- **Web** đọc thẻ kỹ năng từ `api.v_job_skills` (chỉ `required` / `preferred`). Bộ lọc kỹ năng của `api.search_jobs` cũng bỏ qua `mentioned`.
- **`source_detail`:** cho biết luật nào đã quyết, gồm `rule_neg`, `rule_section`, `rule_cue`, `rule_mixed`, `rule_desc`, `model`, `fallback`.

## Đánh giá và kiểm hồi quy

```bash
uv run python scripts/eval_extraction_v2.py score     # F1 gắn kỹ năng, 100 JD
uv run python scripts/eval_en06.py components         # K, M, E, X của 620 cặp (DB chỉ đọc)
uv run python scripts/eval_en06.py report             # nDCG@10, P@10 4 hệ
uv run python scripts/eval_explain.py control         # Guard phải bắt 90/90 câu sửa có chủ ý
uv run python scripts/eval_report_v2.py render        # báo cáo đánh giá từ số đã gom
```

| Lệnh (thêm `PYTHONPATH=src` nếu script yêu cầu) | Đo gì |
|---|---|
| `scripts/location_report.py --input <csv>` | % tin có tỉnh chuẩn hoặc Remote (US-09/AC3, mục tiêu ≥ 95%) |
| `scripts/salary_report.py --input <csv>` | % lương đọc được, phân bố tiền tệ, chuỗi chưa đọc được |
| `scripts/build_jd_gold.py` → `scripts/section_report.py` | Tách section trên 50 JD gán tay (mục tiêu ≥ 90%) |
| `scripts/skill_coverage.py` | Độ phủ từ điển trên danh sách kỹ năng thật |

Nhãn gán tay chứa nội dung tin / CV thật nên **không lên git**; repo chỉ giữ nhãn đã tách khỏi nội dung (`tests/fixtures/`) và số tổng hợp.

## Cấu trúc repo

| Thư mục | Nội dung |
|---|---|
| `src/ingestion/` | Crawler, chuẩn hóa tỉnh / lương / tỷ giá / nhóm nghề / cấp bậc, khử trùng, ghi DB |
| `src/skillkit/` | Cây kỹ năng, so khớp từ điển, tách section, mức bắt buộc / ưu tiên, Tầng 3 LLM |
| `src/cvparser/` | Đọc CV PDF / DOCX, che PII, tách section, hồ sơ kỹ năng |
| `src/embedding/` | Cắt đoạn ≤ 300 token, vector bge-m3 qua Workers AI |
| `src/retrieval/` | BM25 (bm25s), bộ phân tích tiếng Việt |
| `src/ranking/` | Điểm K, M, E, X, H; Top N, chấm 1 JD, HR xếp hạng, khoảng cách kỹ năng |
| `src/explain/` | Bảng bằng chứng, prompt, Guard, cache giải thích AI |
| `src/api/` | FastAPI: route, xác thực JWT, rate limit, số đo |
| `src/batch/` | Worker đọc lô CV của HR, dọn CV quá hạn |
| `src/eval/` | nDCG@10, P@10, bootstrap, kiểm định hoán vị |
| `apps/web/` | Next.js 16 + Supabase Auth, deploy Cloudflare |
| `db/migrations/`, `db/seed/`, `db/tests/` | Schema, dữ liệu tham chiếu, kiểm thử RLS |
| `config/` | Mọi trọng số, ngưỡng, từ điển, nguồn, prompt (`*.yaml`) |
| `scripts/` | Lệnh chạy tay: crawl, nạp, worker, đánh giá, sinh seed |
| `tests/` | `unit/` (CI), `integration/` (cần `TEST_DATABASE_URL`), `fixtures/` |
| `docs/` | Kiến trúc, API, triển khai, ADR, đánh giá, QA |
| `data/`, `models/` | Dữ liệu và model, **không lên git** (xem `data/README.md`) |

`ui/` (Streamlit demo S1), `src/screening/`, `dags/` và `dbt/` không còn dùng (ADR-003).

## CI

Mỗi PR và mỗi lần push lên `main` chạy các job sau:

| Job | Nội dung |
|---|---|
| `lint` | `uv sync --locked`, `ruff check`, `ruff format --check` |
| `test` | `uv run pytest -q` |
| `rls` | Postgres 16 + pgvector trống, giả lập Supabase, chạy mọi migration + seed, `rls_test.sql` và ma trận 6 vai trò |
| `web` | `npm ci`, lint, kiểm kiểu, unit test của `apps/web` |
| `gitleaks` | Quét secret |

Merge vào `main` thì `cv-api-image` build image API lên GHCR để Render deploy.

## Quy ước

- `main` được bảo vệ: PR cần 1 approve của code owner và CI xanh. PR nên dưới 400 dòng.
- Mỗi task một nhánh theo mã task, ví dụ `feat/S2-D02-normalize-salary`. Commit và PR ghi mã task; dùng `Closes #<issue>` để tự đóng issue khi merge.
- Không commit `.env`, `kaggle.json`, API key, CV thật. Không log nội dung CV. Không gửi PII cho LLM.
- Trọng số, ngưỡng, nguồn, từ điển nằm trong `config/*.yaml`, không viết cứng trong code. Đổi trọng số ranker phải ghi số đo trước / sau trong PR.
- Đổi schema thì thêm migration mới (`db/migrations/00NN_*.sql`, số tiếp theo chưa ai dùng), không sửa migration đã merge.
