// S7-D03 · US-30: giải thích AI cho một dòng kết quả đã lưu (docs/api/explain.md).
// POST /explain {request_id, rank} bằng JWT người dùng; API tự kiểm quyền, đọc kết quả đã lưu,
// trả câu đã qua kiểm tra không bịa kỹ năng (S7-D01). "Giải thích này sai" ghi qua RPC
// api.report_explanation trên Supabase.
import { MATCH_API_URL } from "./match-source.ts";

export type ExplainAudience = "seeker" | "hr";
export type ExplainSource = "llm" | "cache" | "template";

export type Explanation = {
  request_id: number;
  rank: number;
  audience: ExplainAudience;
  fit: string;
  improve: string;
  text: string;
  source: ExplainSource;
  reason: string | null;
  model: string | null;
  prompt_version: string;
  cached: boolean;
  cache: "memory" | "db" | null;
};

export type ExplainOutcome =
  | { ok: true; data: Explanation; elapsedMs: number }
  | { ok: false; code: string; message: string; retry: boolean };

export type ExplainAuth = {
  token: () => Promise<string | null>;
  refresh: () => Promise<string | null>;
};

/** Thời gian chờ tối đa: lần đầu API có thể khởi động (Render) + Gemini ~1–4 giây. */
export const EXPLAIN_TIMEOUT_MS = 20_000;

/** Câu tiếng Việt cho từng mã lỗi; `retry` = có nên hiện nút Thử lại. */
const ERRORS: Record<string, { message: string; retry: boolean }> = {
  not_found: { message: "Không tìm thấy kết quả này để giải thích (có thể CV hoặc tin đã bị xóa).", retry: false },
  no_gap: { message: "Kết quả này được chấm trước khi có bảng kỹ năng, hãy chấm lại để có giải thích.", retry: false },
  forbidden: { message: "Bạn không xem được giải thích cho kết quả này.", retry: false },
  unauthorized: { message: "Phiên đăng nhập đã hết, hãy đăng nhập lại.", retry: false },
  rate_limited: { message: "Bạn xem giải thích quá nhanh, thử lại sau 1 phút.", retry: true },
  timeout: { message: "Máy chủ trả lời chậm, thử lại sau ít phút.", retry: true },
  network_error: { message: "Không kết nối được máy chủ, kiểm tra mạng rồi thử lại.", retry: true },
  api_not_configured: { message: "Chưa cấu hình máy chủ giải thích.", retry: false },
};
const DEFAULT_ERROR = { message: "Chưa viết được giải thích, thử lại sau.", retry: true };

export function explainError(code: string): { code: string; message: string; retry: boolean } {
  return { code, ...(ERRORS[code] ?? DEFAULT_ERROR) };
}

export async function requestExplanation(
  requestId: number,
  rank: number,
  auth: ExplainAuth,
  opts: { apiUrl?: string; fetchImpl?: typeof fetch; timeoutMs?: number; signal?: AbortSignal } = {},
): Promise<ExplainOutcome> {
  const apiUrl = opts.apiUrl ?? MATCH_API_URL;
  const doFetch = opts.fetchImpl ?? fetch;
  if (!apiUrl) return { ok: false, ...explainError("api_not_configured") };
  const started = Date.now();
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), opts.timeoutMs ?? EXPLAIN_TIMEOUT_MS);
  const onAbort = () => ctrl.abort();
  opts.signal?.addEventListener("abort", onAbort);
  const call = (token: string) =>
    doFetch(`${apiUrl}/explain`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify({ request_id: requestId, rank }),
      signal: ctrl.signal,
    });
  try {
    let token = await auth.token();
    if (!token) return { ok: false, ...explainError("unauthorized") };
    let res = await call(token);
    if (res.status === 401) {
      token = await auth.refresh(); // token hết hạn giữa chừng: xin token mới, gọi lại 1 lần
      if (!token) return { ok: false, ...explainError("unauthorized") };
      res = await call(token);
    }
    const body = (await res.json().catch(() => null)) as (Explanation & { error?: string }) | null;
    if (!res.ok || !body || typeof body.fit !== "string") {
      const code = body?.error ?? (res.status === 429 ? "rate_limited" : `http_${res.status}`);
      return { ok: false, ...explainError(code) };
    }
    return { ok: true, data: body, elapsedMs: Date.now() - started };
  } catch {
    if (opts.signal?.aborted) return { ok: false, ...explainError("aborted") };
    return { ok: false, ...explainError(ctrl.signal.aborted ? "timeout" : "network_error") };
  } finally {
    clearTimeout(timer);
    opts.signal?.removeEventListener("abort", onAbort);
  }
}

/** Nhãn nguồn câu dưới đoạn giải thích. */
export function sourceLabel(e: Pick<Explanation, "source" | "reason">): string {
  if (e.source !== "template") return "AI viết từ bảng kỹ năng, đã kiểm tra không nhắc kỹ năng ngoài bảng.";
  if (e.reason === "busy") return "Tóm tắt tự động từ bảng kỹ năng (AI đang bận, thử lại sau ít phút để có bản AI).";
  return "Tóm tắt tự động từ bảng kỹ năng.";
}

/** Tiêu đề 2 đoạn theo người đọc: người tìm việc / nhà tuyển dụng. */
export function explanationHeadings(audience: ExplainAudience): { fit: string; improve: string } {
  return audience === "hr"
    ? { fit: "Vì sao ứng viên này hợp", improve: "Nên hỏi thêm khi phỏng vấn" }
    : { fit: "Vì sao việc này hợp với bạn", improve: "Nên bổ sung" };
}

export const FEEDBACK_MAX = 500;

type Rpc = (
  fn: string,
  args: Record<string, unknown>,
) => PromiseLike<{ data: unknown; error: { message?: string; code?: string } | null }>;

/** "Giải thích này sai": lưu câu đang hiện + nguồn + góp ý (tùy chọn). Bấm lại chỉ cập nhật. */
export async function reportExplanation(
  rpc: Rpc,
  e: Pick<Explanation, "request_id" | "rank" | "text" | "source" | "model" | "prompt_version">,
  comment: string,
): Promise<{ ok: true; status: "saved" | "updated" } | { ok: false; message: string }> {
  const { data, error } = await rpc("report_explanation", {
    p_request_id: e.request_id,
    p_rank: e.rank,
    p_text: e.text,
    p_meta: { source: e.source, model: e.model, prompt_version: e.prompt_version },
    p_comment: comment.trim().slice(0, FEEDBACK_MAX) || null,
  });
  if (error) {
    return {
      ok: false,
      message:
        error.code === "P0002"
          ? "Không gửi được: kết quả này không còn hoặc không thuộc tài khoản của bạn."
          : "Chưa gửi được phản hồi, thử lại sau.",
    };
  }
  const status = (data as { status?: string } | null)?.status === "updated" ? "updated" : "saved";
  return { ok: true, status };
}
