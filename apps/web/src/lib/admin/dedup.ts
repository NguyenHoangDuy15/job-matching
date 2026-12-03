// Helper thuần cho trang hàng đợi tin nghi trùng /admin/tin-nghi-trung (S7-T03, US-32).
// Tuyệt đối không dùng dangerouslySetInnerHTML: mọi nội dung JD đều strip HTML về văn bản thuần
// rồi tách dòng/so sánh an toàn bằng React text node.

export const DEDUP_QUEUE_COLUMNS =
  "job_a, job_b, similarity, status, note, reviewed_by, reviewed_at, reviewer_name, reviewer_email, " +
  "a_public_id, a_title, a_company_name, a_provinces, a_sources, a_apply_url, a_salary_raw, " +
  "a_salary_min_vnd, a_salary_max_vnd, a_salary_is_negotiable, a_posted_at, a_valid_through, " +
  "a_status, a_duplicate_of, a_description, a_requirements, " +
  "b_public_id, b_title, b_company_name, b_provinces, b_sources, b_apply_url, b_salary_raw, " +
  "b_salary_min_vnd, b_salary_max_vnd, b_salary_is_negotiable, b_posted_at, b_valid_through, " +
  "b_status, b_duplicate_of, b_description, b_requirements";

export const DEDUP_PAGE_SIZE = 10;
export const DEDUP_MAX_NOTE = 500;

export type DedupStatus = "pending" | "merged" | "distinct";
export type DedupDecision = "merged" | "distinct";

export type DedupQueueRow = {
  job_a: number | string;
  job_b: number | string;
  similarity: number;
  status: DedupStatus;
  note: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  reviewer_name: string | null;
  reviewer_email: string | null;
  a_public_id: string;
  a_title: string;
  a_company_name: string | null;
  a_provinces: string | null;
  a_sources: string | null;
  a_apply_url: string | null;
  a_salary_raw: string | null;
  a_salary_min_vnd: number | string | null;
  a_salary_max_vnd: number | string | null;
  a_salary_is_negotiable: boolean;
  a_posted_at: string | null;
  a_valid_through: string | null;
  a_status: string;
  a_duplicate_of: number | string | null;
  a_description: string | null;
  a_requirements: string | null;
  b_public_id: string;
  b_title: string;
  b_company_name: string | null;
  b_provinces: string | null;
  b_sources: string | null;
  b_apply_url: string | null;
  b_salary_raw: string | null;
  b_salary_min_vnd: number | string | null;
  b_salary_max_vnd: number | string | null;
  b_salary_is_negotiable: boolean;
  b_posted_at: string | null;
  b_valid_through: string | null;
  b_status: string;
  b_duplicate_of: number | string | null;
  b_description: string | null;
  b_requirements: string | null;
};

export const DEDUP_STATUS_TABS: readonly { value: DedupStatus; label: string }[] = [
  { value: "pending", label: "Chờ duyệt" },
  { value: "merged", label: "Đã gộp" },
  { value: "distinct", label: "Không gộp" },
];

export const DEDUP_STATUS_LABEL: Record<DedupStatus, string> = {
  pending: "Chờ duyệt",
  merged: "Đã gộp",
  distinct: "Không gộp",
};

export const DEDUP_STATUS_CLASS: Record<DedupStatus, string> = {
  pending: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
  merged: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
  distinct: "bg-slate-100 text-slate-800 dark:bg-slate-900 dark:text-slate-200",
};

function firstParam(raw: string | string[] | undefined): string {
  if (typeof raw === "string") return raw;
  if (Array.isArray(raw) && typeof raw[0] === "string") return raw[0];
  return "";
}

export function parseDedupParams(params: Record<string, string | string[] | undefined>): {
  status: DedupStatus;
  page: number;
} {
  const rawStatus = firstParam(params["trang-thai"]);
  const status: DedupStatus =
    rawStatus === "merged" || rawStatus === "distinct" ? rawStatus : "pending";
  const rawPage = Number.parseInt(firstParam(params.trang), 10);
  const page = Number.isFinite(rawPage) && rawPage >= 1 ? rawPage : 1;
  return { status, page };
}

export function buildDedupHref(status: DedupStatus, page = 1): string {
  const sp = new URLSearchParams();
  if (status !== "pending") sp.set("trang-thai", status);
  if (page > 1) sp.set("trang", String(page));
  const qs = sp.toString();
  return qs ? `/admin/tin-nghi-trung?${qs}` : "/admin/tin-nghi-trung";
}

/** Loại bỏ thẻ HTML và ký tự điều khiển để hiển thị văn bản thuần an toàn (không dùng innerHTML). */
export function sanitizeJobText(raw: string | null | undefined, maxChars = 4000): string {
  if (!raw) return "";
  const plain = raw
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<\/?(?:p|div|li|br|h[1-6]|tr)[^>]*>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .replace(/\r\n?/g, "\n")
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  if (plain.length <= maxChars) return plain;
  return `${plain.slice(0, maxChars - 1).trimEnd()}…`;
}

export type DiffLine = { text: string; different: boolean };

function normalizeLine(s: string): string {
  return s.toLowerCase().replace(/\s+/g, " ").trim();
}

/** Tách văn bản thành từng dòng và đánh dấu dòng chỉ xuất hiện ở 1 bên để tô nổi khác biệt an toàn. */
export function buildLineDiff(
  textA: string | null | undefined,
  textB: string | null | undefined,
): { linesA: DiffLine[]; linesB: DiffLine[] } {
  const cleanA = sanitizeJobText(textA)
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const cleanB = sanitizeJobText(textB)
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

  const setA = new Set(cleanA.map(normalizeLine));
  const setB = new Set(cleanB.map(normalizeLine));

  return {
    linesA: cleanA.map((text) => ({ text, different: !setB.has(normalizeLine(text)) })),
    linesB: cleanB.map((text) => ({ text, different: !setA.has(normalizeLine(text)) })),
  };
}

/** So sánh 2 giá trị ngắn (tiêu đề, công ty, tỉnh, lương, ngày) không phân biệt khoảng trắng/hoa thường. */
export function fieldsDiffer(a: string | null | undefined, b: string | null | undefined): boolean {
  return normalizeLine(a ?? "") !== normalizeLine(b ?? "");
}

export function formatDedupSalary(
  raw: string | null,
  minVnd: number | string | null,
  maxVnd: number | string | null,
  negotiable: boolean,
): string {
  const min = minVnd !== null && minVnd !== "" ? Number(minVnd) : null;
  const max = maxVnd !== null && maxVnd !== "" ? Number(maxVnd) : null;
  const fmtM = (n: number) => `${Math.round(n / 100_000) / 10} triệu`;
  if (min !== null && Number.isFinite(min) && max !== null && Number.isFinite(max)) {
    return `${fmtM(min)} – ${fmtM(max)} VND`;
  }
  if (min !== null && Number.isFinite(min)) return `Từ ${fmtM(min)} VND`;
  if (max !== null && Number.isFinite(max)) return `Tới ${fmtM(max)} VND`;
  if (raw?.trim()) return sanitizeJobText(raw, 120);
  return negotiable ? "Thỏa thuận" : "Chưa nêu";
}

export function formatSimilarityPct(sim: number): string {
  if (!Number.isFinite(sim)) return "—";
  return `${Math.round(Math.max(0, Math.min(1, sim)) * 1000) / 10}%`;
}

export function sanitizeDedupNote(
  raw: string | null | undefined,
): { ok: true; value: string | null } | { ok: false; error: string } {
  const cleaned = (raw ?? "")
    .replace(/\r\n?/g, "\n")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .trim();
  if (!cleaned) return { ok: true, value: null };
  if (cleaned.length > DEDUP_MAX_NOTE) {
    return { ok: false, error: `Ghi chú quá dài (tối đa ${DEDUP_MAX_NOTE} ký tự).` };
  }
  return { ok: true, value: cleaned };
}

export function adminDedupErrorMessage(
  err: { code?: string | null; message?: string | null } | null | undefined,
): string {
  switch (err?.code) {
    case "42501":
      return "Bạn không có quyền quản trị để duyệt tin nghi trùng.";
    case "P0002":
      return "Không tìm thấy cặp tin nghi trùng này (có thể đã được dọn khỏi hàng đợi).";
    case "40001":
      return "Cặp tin này vừa được quản trị viên khác xử lý với quyết định ngược lại. Hãy tải lại danh sách.";
    case "22023":
      return "Quyết định hoặc ghi chú không hợp lệ (tối đa 500 ký tự).";
    case "PGRST202":
    case "PGRST205":
      return "Database chưa có migration 0046 (hàng đợi tin nghi trùng). Báo nhóm chạy migration rồi thử lại.";
    default:
      return "Chưa lưu được quyết định, hãy thử lại.";
  }
}
