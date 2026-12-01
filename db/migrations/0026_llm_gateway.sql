-- =====================================================================================
--  Migration 0026 — Tầng 3 LLM Gateway của phễu gắn kỹ năng (S5-D04, EN-05)
--  API (/jd/parse, /match/single-jd) chạy bằng role chỉ đọc matcher_ro. Tầng 3 cần:
--    ops.llm_cache  đọc + ghi kết quả LLM theo SHA-256 nội dung JD (purpose jd_extract)
--    ops.llm_usage  ghi token / chi phí mỗi lần gọi (admin đọc ở dashboard, 0001)
--  Cấp ĐÚNG 2 bảng này, không thêm quyền nào khác: matcher_ro vẫn không đọc dữ liệu người dùng
--  (app.*) và không đọc được ops.llm_usage. Bảng đã có từ 0001 (RLS bật, chỉ service_role).
--  Bước crawl dùng kết nối chủ sở hữu (DATABASE_URL), không cần migration này.
--  Chạy lại nhiều lần được. Cần 0001, 0012 (matcher_ro).
-- =====================================================================================

grant usage on schema ops to matcher_ro;

grant select, insert on ops.llm_cache to matcher_ro;
drop policy if exists matcher_llm_read on ops.llm_cache;
create policy matcher_llm_read on ops.llm_cache for select to matcher_ro
  using (purpose = 'jd_extract');
drop policy if exists matcher_llm_write on ops.llm_cache;
create policy matcher_llm_write on ops.llm_cache for insert to matcher_ro
  with check (purpose = 'jd_extract');

grant insert on ops.llm_usage to matcher_ro;
drop policy if exists matcher_llm_usage on ops.llm_usage;
create policy matcher_llm_usage on ops.llm_usage for insert to matcher_ro
  with check (purpose = 'jd_extract' and cost_usd >= 0 and input_tokens >= 0 and output_tokens >= 0);
