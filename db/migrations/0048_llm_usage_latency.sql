-- =====================================================================================
--  Migration 0048 — ops.llm_usage.latency_ms (EN-05, S8)
--  AC EN-05: mỗi lượt LLM ghi đủ tokens_in, tokens_out, cost_usd, latency_ms. Bảng 0001 thiếu
--  cột thời gian; Tầng 3 (jd_extract) và giải thích AI (explain) giờ ghi số mili-giây của lượt
--  gọi Gemini (trúng cache: thời gian tra cache).
--  Cột cho phép null: dòng cũ không có số đo. Quyền insert của matcher_ro (0026, 0043) cấp trên
--  cả bảng nên áp dụng luôn cho cột mới; policy matcher_llm_usage không đổi.
--  API chạy được cả khi chưa chạy file này (gặp UndefinedColumn thì ghi như cũ, không kèm cột).
--  Chạy lại nhiều lần được.
-- =====================================================================================

alter table ops.llm_usage
  add column if not exists latency_ms integer check (latency_ms is null or latency_ms >= 0);

comment on column ops.llm_usage.latency_ms is
  'Mili-giây của lượt gọi LLM (trúng cache: thời gian tra cache). Null: dòng trước 0048.';
