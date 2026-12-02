// Mở lại một lượt Chấm độ khớp đã lưu (S5-H05 · US-20 · wireframe_match_jd màn 5).
// Đọc: api.get_single_match(id) (migration 0022) cho trang /cham-do-khop/{id};
// danh sách: api.v_my_single_history (migration 0027). Import có đuôi .ts để `node --test` chạy được.
import { SCORE_DISCLAIMER, weightsFor, weightsOfVersion, type ComponentKey, type Components } from "./match.ts";
import type { SingleMatchResponse, SingleWarning } from "./match-single.ts";
import type { SkillGap } from "./skill-gap.ts";

/** Đúng dạng jsonb api.get_single_match trả về. */
export type SavedSingleMatch = {
  request_id: number;
  cv_id: string;
  created_at: string;
  engine_version: string;
  corpus_size: number | null;
  latency_ms: number | null;
  score: number;
  components: Components;
  gap: Partial<SkillGap> | null;
  explanation: string | null;
  job: {
    public_id: string | null;
    origin: "crawled" | "user_paste" | "hr";
    title: string | null;
    company: string | null;
    status: string | null;
    valid_through: string | null;
    apply_url: string | null;
    /** Chỉ có với JD người dùng dán / tải lên, và chỉ trả cho chính người đó. */
    jd_text: string | null;
  };
};

/** Một dòng api.v_my_single_history. */
export type SingleHistoryRow = {
  id: number;
  cv_id: string | null;
  created_at: string;
  score_h: number;
  job_public_id: string | null;
  job_origin: string | null;
  job_title: string | null;
  company_name: string | null;
  job_is_open: boolean | null;
};

/** Câu cảnh báo giống WARNINGS_VI của API (src/ranking/single.py) để màn mở lại nói cùng một giọng. */
const WARN_VI = {
  job_closed: "Tin này đã đóng hoặc hết hạn: điểm chấm theo nội dung tin lúc đóng.",
  components_dropped: (k: number) => `Điểm chỉ dựa trên ${k}/4 thành phần, trọng số đã chia lại (tổng vẫn bằng 1).`,
  cv_not_confirmed: "CV chưa xác nhận hồ sơ: xác nhận để điểm sát hơn.",
};

function isOpen(job: SavedSingleMatch["job"], today: string): boolean {
  return job.origin === "crawled" && job.status === "open" && (job.valid_through == null || job.valid_through >= today);
}

/**
 * Đổi lượt đã lưu thành dạng báo cáo của POST /match/single-jd để dùng lại JdReport + SkillGapTable.
 * DB không lưu warnings / weights_used: tính lại từ dữ liệu đã lưu (thành phần null, tin đã đóng, CV chưa
 * xác nhận). Kỹ năng khớp / thiếu lấy từ gap. `today` dạng "YYYY-MM-DD" theo giờ Việt Nam.
 */
export function fromSaved(s: SavedSingleMatch, opts: { cvConfirmed: boolean; today: string }): SingleMatchResponse {
  const gap: SkillGap = { missing: s.gap?.missing ?? [], weak: s.gap?.weak ?? [], strong: s.gap?.strong ?? [] };
  const open = isOpen(s.job, opts.today);
  const dropped = (Object.keys(s.components) as ComponentKey[]).filter((k) => s.components[k] == null);
  const warnings: SingleWarning[] = [];
  if (s.job.origin === "crawled" && !open) warnings.push({ code: "job_closed", message_vi: WARN_VI.job_closed });
  if (dropped.length) {
    warnings.push({ code: "components_dropped", message_vi: WARN_VI.components_dropped(4 - dropped.length), missing: dropped });
  }
  if (!opts.cvConfirmed) warnings.push({ code: "cv_not_confirmed", message_vi: WARN_VI.cv_not_confirmed });

  return {
    request_id: s.request_id,
    cv_id: s.cv_id,
    source: s.job.origin === "crawled" ? "job" : "text",
    job: {
      public_id: s.job.public_id,
      origin: s.job.origin === "crawled" ? "crawled" : "user_paste",
      title: s.job.title ?? "",
      company: s.job.company,
      provinces: [],
      work_mode: "unknown",
      seniority: "unknown",
      years_exp_min: null,
      valid_through: s.job.valid_through,
      apply_url: s.job.apply_url,
      in_corpus: open,
    },
    score: Number(s.score),
    components: s.components,
    // DB không lưu weights_used: dựng lại theo ĐÚNG phiên bản engine đã chấm lượt này (v1.1 ≠ v1.2)
    weights_used: weightsFor(s.components, weightsOfVersion(s.engine_version)),
    explanation: s.explanation ?? "",
    skills_matched: [...gap.weak, ...gap.strong],
    skills_missing: gap.missing,
    gap,
    warnings,
    engine_version: s.engine_version,
    corpus_size: s.corpus_size ?? 0,
    latency_ms: s.latency_ms ?? 0,
    scored_at: s.created_at,
    note: SCORE_DISCLAIMER,
  };
}

/** Id lượt chấm trên URL /cham-do-khop/{id}: số nguyên dương, không thì null. */
export function parseRequestId(raw: string): number | null {
  return /^\d{1,18}$/.test(raw) && Number(raw) > 0 ? Number(raw) : null;
}

/** Tên dòng lịch sử: tên tin, hoặc "JD bạn dán" khi JD dán / file không có tiêu đề. */
export function historyTitle(row: Pick<SingleHistoryRow, "job_origin" | "job_title">): string {
  const t = row.job_title?.trim();
  if (row.job_origin === "crawled") return t || "Tin không còn trên hệ thống";
  return t || "JD bạn dán";
}

/** Nhãn cạnh tên: JD dán / Đã đóng / không gì. */
export function historyTag(row: Pick<SingleHistoryRow, "job_origin" | "job_is_open">): "JD dán" | "Đã đóng" | null {
  if (row.job_origin !== "crawled") return "JD dán";
  return row.job_is_open === false ? "Đã đóng" : null;
}
