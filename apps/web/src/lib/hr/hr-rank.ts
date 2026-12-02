// Helper thuần cho danh sách ứng viên xếp hạng của HR (S6-T04, US-25).
// Nguồn kết quả: api.v_hr_ranked_candidates (migration 0036).
// Đổi Top N (5 / 10 / 20 / Tất cả) và bộ lọc chỉ cắt trên tập đã tải (client-side), KHÔNG gọi lại API chấm.
import { matchError, type MatchError } from "../match-errors.ts";
import { MATCH_API_URL, type MatchAuth } from "../match-source.ts";

export type ReviewStatus = "new" | "shortlist" | "rejected";
export type TopNOption = 5 | 10 | 20 | "all";

export const TOP_N_OPTIONS: readonly { value: TopNOption; label: string }[] = [
  { value: 5, label: "Top 5" },
  { value: 10, label: "Top 10" },
  { value: 20, label: "Top 20" },
  { value: "all", label: "Tất cả" },
];

export const REVIEW_STATUS_LABEL: Record<ReviewStatus, string> = {
  new: "Mới",
  shortlist: "Shortlist",
  rejected: "Loại",
};

export const REVIEW_STATUS_CLASS: Record<ReviewStatus, string> = {
  new: "bg-muted text-muted-foreground",
  shortlist: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
  rejected: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200",
};

export type GapSkillItem = {
  skill_id: string;
  name: string;
  level: "required" | "preferred";
  cv_skill?: string | null;
  relation?: string | null;
  evidence_level?: string | null;
  evidence?: string | null;
  credit?: number;
};

export type CandidateGap = {
  missing?: GapSkillItem[];
  weak?: GapSkillItem[];
  strong?: GapSkillItem[];
};

export type RankedCandidateRow = {
  request_id: number | string;
  ranked_at: string;
  engine_version: string;
  ranked_total: number;
  job_id: number | string;
  cv_id: string;
  rank: number;
  display_name: string;
  target_title: string | null;
  years_exp: number | string | null;
  score_h: number | string;
  k: number | null;
  m: number | null;
  e: number | null;
  x: number | null;
  gap: CandidateGap | null;
  explanation: string | null;
  review_status: ReviewStatus;
  review_note: string | null;
  review_updated_at: string | null;
  cv_skill_slugs: string[] | null;
};

export type CandidateFilters = {
  minYears: number | null;
  requiredSkills: string[];
  reviewStatus?: ReviewStatus | "all";
};

export function toNumeric(v: number | string | null | undefined): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

/** Hiển thị thành phần K / M / E / X trên thang 0–100; null → "—". */
export function formatScoreComponent(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return String(Math.round(Math.max(0, Math.min(1, v)) * 100));
}

export function formatScoreH(v: number | string | null | undefined): string {
  const n = toNumeric(v);
  if (n === null) return "—";
  return n.toLocaleString("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

/** Kiểm tra ứng viên có đáp ứng kỹ năng `slug` (trực tiếp hoặc khớp trong gap strong/weak). */
export function candidateHasSkill(c: Pick<RankedCandidateRow, "cv_skill_slugs" | "gap">, slug: string): boolean {
  if (c.cv_skill_slugs?.includes(slug)) return true;
  const matched = [...(c.gap?.strong ?? []), ...(c.gap?.weak ?? [])];
  return matched.some((g) => g.skill_id === slug || g.cv_skill === slug);
}

/**
 * Lọc theo năm kinh nghiệm + kỹ năng bắt buộc rồi cắt Top N hoàn toàn tại client.
 * Giữ nguyên thứ tự `rank` ổn định đã chốt từ backend.
 */
export function filterAndSliceCandidates(
  all: readonly RankedCandidateRow[],
  filters: CandidateFilters,
  topN: TopNOption,
): { filtered: RankedCandidateRow[]; visible: RankedCandidateRow[] } {
  const filtered = all.filter((c) => {
    if (filters.reviewStatus && filters.reviewStatus !== "all" && c.review_status !== filters.reviewStatus) {
      return false;
    }
    if (filters.minYears !== null) {
      const yrs = toNumeric(c.years_exp);
      if (yrs === null || yrs < filters.minYears) return false;
    }
    for (const slug of filters.requiredSkills) {
      if (!candidateHasSkill(c, slug)) return false;
    }
    return true;
  });

  const visible = topN === "all" ? filtered : filtered.slice(0, topN);
  return { filtered, visible };
}

export type TriggerHrRankResult =
  | { ok: true; requestId: number | null; rankedCount: number; latencyMs: number }
  | { ok: false; error: MatchError };

export const HR_RANK_TIMEOUT_MS = 45_000;

/** Gọi POST /match/hr-rank đúng 1 lần khi HR bấm chấm xếp hạng cho JD. */
export async function triggerHrRank(
  jobId: number,
  opts: {
    auth: MatchAuth;
    apiUrl?: string;
    signal?: AbortSignal;
    fetchImpl?: typeof fetch;
    timeoutMs?: number;
  },
): Promise<TriggerHrRankResult> {
  const apiUrl = opts.apiUrl ?? MATCH_API_URL;
  const doFetch = opts.fetchImpl ?? fetch;
  if (!apiUrl) {
    return {
      ok: false,
      error: {
        ...matchError("matcher_not_configured"),
        message: "Chưa cấu hình địa chỉ API chấm điểm (NEXT_PUBLIC_CV_API_URL).",
      },
    };
  }

  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, opts.timeoutMs ?? HR_RANK_TIMEOUT_MS);
  const onAbort = () => ctrl.abort(opts.signal?.reason);
  opts.signal?.addEventListener("abort", onAbort);

  const post = (token: string) =>
    doFetch(`${apiUrl}/match/hr-rank`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ job_id: jobId }),
      signal: ctrl.signal,
    });

  try {
    let token = await opts.auth.token();
    if (!token) return { ok: false, error: matchError("unauthorized") };
    let res = await post(token);
    if (res.status === 401) {
      token = await opts.auth.refresh();
      if (!token) return { ok: false, error: matchError("unauthorized") };
      res = await post(token);
    }
    const body = (await res.json().catch(() => null)) as {
      request_id?: number;
      ranked_count?: number;
      latency_ms?: number;
      message_vi?: string;
    } | null;

    if (!res.ok) {
      const vi = typeof body?.message_vi === "string" && body.message_vi.trim() ? body.message_vi : null;
      if (res.status === 403) {
        return {
          ok: false,
          error: {
            code: "unauthorized",
            title: "Chỉ nhà tuyển dụng được dùng",
            message: vi ?? "Bạn không có quyền chấm xếp hạng cho JD này.",
            retry: false,
          },
        };
      }
      if (res.status === 422) {
        return {
          ok: false,
          error: {
            code: "jd_invalid",
            title: "Chưa thể chấm xếp hạng",
            message: vi ?? "Chưa có CV nào xử lý xong (parsed) để chấm.",
            retry: false,
          },
        };
      }
      if (res.status === 429) return { ok: false, error: matchError("rate_limited") };
      if (res.status === 503) return { ok: false, error: matchError("engine_warming") };
      return { ok: false, error: { ...matchError("unknown"), title: "Chưa chấm xếp hạng được" } };
    }

    return {
      ok: true,
      requestId: typeof body?.request_id === "number" ? body.request_id : null,
      rankedCount: typeof body?.ranked_count === "number" ? body.ranked_count : 0,
      latencyMs: typeof body?.latency_ms === "number" ? body.latency_ms : 0,
    };
  } catch (err) {
    if (opts.signal?.aborted) throw err;
    return { ok: false, error: timedOut ? matchError("timeout") : matchError("network") };
  } finally {
    clearTimeout(timer);
    opts.signal?.removeEventListener("abort", onAbort);
  }
}
