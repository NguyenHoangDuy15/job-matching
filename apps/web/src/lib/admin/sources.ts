// Helper thuần cho trang quản trị nguồn crawl /admin/nguon và API kích hoạt crawl-daily.yml (S7-T02, US-31).
import type { RunStatus, RunType } from "./crawl-runs.ts";

export const ADMIN_SOURCE_COLUMNS =
  "id, code, name, base_url, method, rate_limit_ms, is_enabled, hourly_enabled, robots_checked_at, " +
  "tos_note, last_run_id, last_run_status, last_run_type, last_run_started_at, last_run_finished_at, " +
  "last_items_seen, last_items_new, last_items_updated, last_items_closed, last_http_errors, " +
  "has_active_run, runs_7d, failed_runs_7d, error_rate_7d";

export const CRAWL_WORKFLOW_FILE = "crawl-daily.yml";
export const DEFAULT_GITHUB_REPO = "NguyenHoangDuy15/job-matching";
export const DEFAULT_GITHUB_REF = "main";
export const DEFAULT_MANUAL_MAX_JOBS = "150";

export type AdminSourceRow = {
  id: number;
  code: string;
  name: string;
  base_url: string;
  method: "jsonld" | "api" | "html" | "dataset";
  rate_limit_ms: number;
  is_enabled: boolean;
  hourly_enabled: boolean;
  robots_checked_at: string | null;
  tos_note: string | null;
  last_run_id: number | string | null;
  last_run_status: RunStatus | null;
  last_run_type: RunType | null;
  last_run_started_at: string | null;
  last_run_finished_at: string | null;
  last_items_seen: number | null;
  last_items_new: number | null;
  last_items_updated: number | null;
  last_items_closed: number | null;
  last_http_errors: number | null;
  has_active_run: boolean;
  runs_7d: number;
  failed_runs_7d: number;
  error_rate_7d: number | string | null;
};

export const METHOD_LABEL: Record<AdminSourceRow["method"], string> = {
  jsonld: "JSON-LD",
  api: "API",
  html: "HTML",
  dataset: "Dataset",
};

const SOURCE_CODE_RE = /^[a-z0-9_]{1,40}$/;
const REPO_RE = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
const REF_RE = /^[A-Za-z0-9._/-]{1,80}$/;

export function parseSourceId(raw: string | number | undefined): number | null {
  const n = typeof raw === "number" ? raw : Number.parseInt(String(raw ?? ""), 10);
  return Number.isSafeInteger(n) && n >= 1 && n <= 32767 ? n : null;
}

export function isValidSourceCode(code: string | null | undefined): code is string {
  return typeof code === "string" && SOURCE_CODE_RE.test(code);
}

/** Dịch mã lỗi RPC api.admin_toggle_source / api.admin_request_crawl (migration 0045). */
export function adminSourceErrorMessage(
  err: { code?: string | null; message?: string | null } | null | undefined,
): { status: number; message: string } {
  const code = err?.code ?? "";
  const msg = (err?.message ?? "").toLowerCase();

  if (code === "42501") {
    return { status: 403, message: "Bạn không có quyền quản trị nguồn thu thập." };
  }
  if (code === "P0002") {
    return { status: 404, message: "Không tìm thấy nguồn thu thập." };
  }
  if (code === "PGRST202" || code === "PGRST205") {
    return {
      status: 503,
      message: "Database chưa có migration 0045 (quản trị nguồn crawl). Báo nhóm chạy migration rồi thử lại.",
    };
  }
  if (code === "22023") {
    if (msg.includes("disabled")) {
      return { status: 400, message: "Nguồn đang tắt — hãy bật nguồn trước khi bấm Chạy ngay." };
    }
    return { status: 400, message: "Yêu cầu không hợp lệ." };
  }
  if (code === "23505") {
    if (msg.includes("cooldown")) {
      return {
        status: 409,
        message: "Nguồn vừa được chạy tay trong 10 phút gần đây. Hãy đợi hết thời gian chờ rồi thử lại.",
      };
    }
    return {
      status: 409,
      message: "Nguồn đang có lượt crawl ở trạng thái chờ hoặc đang chạy.",
    };
  }
  return { status: 500, message: "Chưa xử lý được yêu cầu nguồn crawl, hãy thử lại." };
}

export type DispatchOutcome =
  | { ok: true; workflowUrl: string }
  | { ok: false; code: "not_configured" | "auth_failed" | "github_error" | "network_error"; message: string; reason: string };

/**
 * Kích hoạt workflow_dispatch của .github/workflows/crawl-daily.yml từ server.
 * Không nhận tên workflow/repo/ref từ client; không ghi token hay body nội bộ vào kết quả trả về.
 */
export async function dispatchCrawlWorkflow(params: {
  sourceCode: string;
  runId: number;
  token: string | undefined;
  repo?: string;
  ref?: string;
  maxJobs?: string;
  fetchImpl?: typeof fetch;
}): Promise<DispatchOutcome> {
  const token = (params.token ?? "").trim();
  if (!token) {
    return {
      ok: false,
      code: "not_configured",
      reason: "dispatch_token_missing",
      message: "Máy chủ chưa cấu hình GITHUB_DISPATCH_TOKEN nên chưa thể kích hoạt GitHub Actions.",
    };
  }
  if (!isValidSourceCode(params.sourceCode)) {
    return {
      ok: false,
      code: "github_error",
      reason: "invalid_source_code",
      message: "Mã nguồn không hợp lệ để kích hoạt workflow.",
    };
  }

  const repo = (params.repo ?? "").trim() || DEFAULT_GITHUB_REPO;
  const ref = (params.ref ?? "").trim() || DEFAULT_GITHUB_REF;
  if (!REPO_RE.test(repo) || !REF_RE.test(ref)) {
    return {
      ok: false,
      code: "not_configured",
      reason: "invalid_dispatch_config",
      message: "Cấu hình repo/branch kích hoạt workflow trên máy chủ không hợp lệ.",
    };
  }

  const maxJobs = /^\d+$/.test((params.maxJobs ?? "").trim())
    ? (params.maxJobs ?? "").trim()
    : DEFAULT_MANUAL_MAX_JOBS;
  const doFetch = params.fetchImpl ?? fetch;
  const url = `https://api.github.com/repos/${repo}/actions/workflows/${CRAWL_WORKFLOW_FILE}/dispatches`;
  const workflowUrl = `https://github.com/${repo}/actions/workflows/${CRAWL_WORKFLOW_FILE}`;

  try {
    const res = await doFetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "jobmatch-admin-dispatch",
      },
      body: JSON.stringify({
        ref,
        inputs: {
          sources: params.sourceCode,
          max_jobs: maxJobs,
          run_id: String(params.runId),
        },
      }),
    });

    if (res.status === 204 || (res.status >= 200 && res.status < 300)) {
      return { ok: true, workflowUrl };
    }
    if (res.status === 401 || res.status === 403) {
      return {
        ok: false,
        code: "auth_failed",
        reason: `github_auth_${res.status}`,
        message: "Token kích hoạt GitHub Actions không hợp lệ hoặc thiếu quyền actions:write.",
      };
    }
    return {
      ok: false,
      code: "github_error",
      reason: `github_http_${res.status}`,
      message: `Không kích hoạt được workflow crawl-daily trên GitHub Actions (HTTP ${res.status}).`,
    };
  } catch {
    return {
      ok: false,
      code: "network_error",
      reason: "github_network_error",
      message: "Không kết nối được tới GitHub API để kích hoạt crawl, hãy thử lại.",
    };
  }
}

/** Chu kỳ poll có backoff (giây → ms) khi có lượt crawl đang queued/running. */
export function nextPollDelayMs(attempt: number): number {
  const steps = [5_000, 10_000, 15_000, 30_000];
  return steps[Math.min(Math.max(0, attempt), steps.length - 1)];
}
