# S7-D05 · F1 trích kỹ năng lần 2 trên 100 JD

Đo 02/12/2026 · US-10 (#401) · Issue #580 · Lệnh: `uv run python scripts/eval_extraction_v2.py score`

**Kết quả (nhãn đã có người kiểm, 03/12): F1 gộp 100 JD = 0,832 (AC ≥ 0,80: đạt).** Trên 50 JD
mới giữ kín (không dùng để sửa từ điển): **0,821**. Từ điển sửa xong ở bản `dict-eb598164`.
(Bản 02/12, trước khi anh Duy kiểm tay: gộp 0,839, test 0,831.)

## 1. Cách đo, và vì sao chia 2 tập

Sửa alias dựa vào đúng các JD dùng để đo thì F1 tăng nhưng không cho biết chất lượng thật. Nên:

| Tập | JD | Dùng để | Nhãn |
|---|---|---|---|
| **Dev** | 50 JD cũ của lần 1 (S2-D07, `data/eval/jd_gold.jsonl`) | tìm lỗi, sửa từ điển | `tests/fixtures/jd_gold/skills_gold.csv` (597 thẻ) |
| **Test giữ kín** | 50 tin đang mở trên production, chia theo nhóm nghề (Product/BA/Khác 14, DevOps 7, Backend 7, QA 6, Data & AI 6, Fullstack 4, Mobile 3, Frontend 3), nguồn TopCV 20 / ITviec 18 / VietnamWorks 12 | chỉ để đo | `tests/fixtures/jd_gold/skills_gold_test.csv` (956 dòng → 912 thẻ sau kiểm tay) |

- Nhãn tập test ghi bằng **tên** kỹ năng (không phải mã), theo đúng quy ước lần 1: chỉ mục Yêu cầu /
  Ưu tiên; công nghệ, công cụ, phương pháp, nghiệp vụ, chứng chỉ, ngoại ngữ, kỹ năng mềm có tên rõ;
  không ghi phẩm chất chung, bằng cấp, số năm.
- Nhãn được **commit trước khi sửa từ điển** (commit `c53191f`, đã đẩy lên GitHub).
- Thẻ máy tập test chạy đúng đường production (`label_columns`, theo từng mục của tin).
- Tầng 3 (LLM) tắt khi đo: số đo là của từ điển + luật mức.

**Ai gán nhãn tập test:** Claude đọc 50 JD và ghi 888 nhãn mà không xem thẻ máy. Sau đó đối chiếu
89 thẻ máy không có trong nhãn: **47 thẻ** là kỹ năng JD yêu cầu rõ mà nhãn bỏ sót (ví dụ "cẩn
thận", "tư duy phân tích", "HTTP methods", "Database (SQL)") → bổ sung vào nhãn; 42 thẻ giữ là thẻ
sai (ví dụ "networking (connecting with people)", "Quản trị mạng" là tên ngành học). Lần 1 cũng
dựng nhãn từ thẻ máy có người duyệt. Nếu KHÔNG đối chiếu, tập test trước khi sửa là F1 0,788.
**Anh Duy kiểm 15 JD (289 nhãn, 30% tập test), 03/12:** xóa 3, thêm 22 (chủ yếu khái niệm chi
tiết: Ranking, Classification, System Engineering, Platform Engineering, Hallucination Detection,
Ad Mediation…). Độ đồng thuận nhãn Claude so với bản đã kiểm: **P 0,99 · R 0,929 · F1 0,958** —
nhãn Claude gần như không sai, bỏ sót ~7%. Áp vào nhãn chuẩn: thêm 22, xóa "api" (p_2289, trùng
RESTful API). **Giữ** Objective-C, Swift của p_2741: hai tên này có trong dòng thẻ kỹ năng cuối mục
Yêu cầu của tin ITviec ("iOS, Android, Algorithms, English, Objective C, Swift…"), và quy ước gán
nhãn tính dòng thẻ này ở mọi tin ITviec. Nhãn chuẩn tập test: 935 → 956 dòng.

## 2. Kết quả

| Tập · chỉ kỹ năng (nhãn đã kiểm) | P trước | R trước | **F1 trước** | P sau | R sau | **F1 sau** |
|---|---|---|---|---|---|---|
| Dev (50 JD cũ) | 0,995 | 0,673 | 0,803 | 0,993 | 0,742 | **0,849** |
| Test giữ kín (50 JD mới) | 0,940 | 0,717 | 0,813 | 0,938 | 0,730 | **0,821** |
| **Gộp 100 JD** | 0,960 | 0,700 | 0,810 | 0,959 | 0,735 | **0,832** |

- Tập dev tăng 0,046, tập test giữ kín tăng 0,008: alias sửa từ lỗi của 50 JD cũ chỉ khái quát
  được một phần sang tin mới. Con số trung thực cho chất lượng là **0,821**.
- Precision giữ nguyên (dev 0,993; test 0,938).

Tập test theo nhóm nghề (F1 sau, nhãn đã kiểm): Backend 0,944 · Frontend 0,883 · Fullstack 0,830 ·
QA 0,805 · DevOps 0,788 · Product/BA/Khác 0,779 · Mobile 0,757 · Data & AI 0,755. Theo nguồn:
ITviec 0,874 · TopCV 0,807 · VietnamWorks 0,757 (`reports/eval_extraction_s7d05_sau_kt.json`).

## 3. Đã sửa gì trong từ điển (`config/skills.yaml`)

**Alias cho 14 kỹ năng đã có**, chỉ lấy từ lỗi tập dev, cách viết dùng chung được:
Làm việc nhóm ("làm việc theo nhóm", "tinh thần đồng đội", "part of a team"), Tự học ("chủ động học
hỏi", "tự tìm hiểu", "self-learn"), Thích nghi ("adapt quickly", "thích nghi nhanh"), Stakeholder
Management ("influence stakeholders"…), Mentoring ("mentor", "kèm cặp"), Thuyết trình ("kỹ năng /
khả năng trình bày"), Phân tích nghiệp vụ ("business analyst"), Technical Documentation ("xây dựng
tài liệu kỹ thuật"), Recommender Systems, Test Case Design ("kịch bản kiểm thử"), Mobile Testing,
Lãnh đạo ("trưởng nhóm", "lead the team"), Query Optimization ("tối ưu query"), Quản lý thời gian.

**Không thêm**: lỗi chính tả riêng một tin ("Kubenetes", "ISTBQ"), viết tắt quá ngắn ("Ai" cho
Illustrator, "Ps" cho Photoshop), suy diễn ("sao lưu dữ liệu" → Veeam).

**18 kỹ năng mới**, mỗi kỹ năng có trong ≥ 3 tin của kho thật: Thiết kế đồ họa (86 tin), After
Effects (44), Premiere Pro (40), InDesign (35), CapCut (34), Canva (33), Dựng video (20), SDLC (54),
Marketing, Kỹ năng bán hàng, B2B Sales, Business Development, Tư duy chiến lược, Quản trị hệ thống,
ITIL (tách khỏi CMMI, trước đây bị gộp nhầm), MCSA, MCSE, User Research.

**Luật chống nhận nhầm** (từ đọc tay, mục 4):
- Marketing, Thiết kế đồ họa: không nhận khi đứng cạnh "ngành / chuyên ngành / tốt nghiệp / degree /
  bachelor / major" (là tên ngành học).
- Kỹ năng bán hàng: không có "bán hàng" / "sales" trần (trùng "trang / phần mềm bán hàng" trong tin
  IT, bắt được ở CV mẫu cv03); không nhận khi đứng cạnh "đào tạo / học hỏi" (là quyền lợi).

Thêm 2 CV mẫu đổi kết quả đúng: cv02 "Volunteer data mentor" → Mentoring (chỉ liệt kê).

## 4. Ảnh hưởng trên toàn kho (1.586 tin crawl đang mở, chạy thử, chưa ghi DB)

| Chỉ số | Trước | Sau |
|---|---|---|
| Thẻ bắt buộc/ưu tiên trung bình mỗi tin | 9,67 | 10,08 |
| Tin có ≥ 3 thẻ | 1.337 | 1.379 |
| Tin < 3 thẻ (phải gọi Tầng 3 LLM) | 249 | **207** (−42) |
| Thẻ thêm / mất | | +665 / −20 (CMMI → ITIL) |

**Đọc tay thẻ mới phát sinh:** lần 1, 100 thẻ ngẫu nhiên: 91 đúng (sai: 6 tên ngành học "Thiết kế đồ
họa", 3 "được đào tạo kỹ năng bán hàng") → thêm luật ở mục 3 → lần 2, 100 thẻ khác: **97 đúng**. Còn
sai: "mong muốn phát triển trong lĩnh vực kinh doanh B2B", "tốt nghiệp chuyên ngành … Dựng phim",
"phần mềm dựng video marketing".

## 5. Còn lại

- **Chạy lại toàn kho trên production (cần duyệt):** nạp `db/seed/seed_skills.sql` (402 kỹ năng,
  1.417 cách viết) vào `ref.skills` / `ref.skill_aliases`, rồi
  `label_skills.py --apply --stale --only-open` (model_version đổi nên tin cũ tự gắn lại; thẻ HR sửa
  tay giữ nguyên). CV đã tải KHÔNG tự đọc lại (hồ sơ người dùng đã xác nhận không được đổi ngầm).
- Bỏ sót lớn nhất ở tập test (để task sau, KHÔNG sửa theo tập test): nghiệp vụ ngân hàng / tài chính
  ghi "Banking", "Finance" (12), công cụ AI (Claude, ChatGPT, Gemini, Cursor, Claude Code, AI Agents),
  các khái niệm ML (Embeddings, Feature Engineering, Model Evaluation).
