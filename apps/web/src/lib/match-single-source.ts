// Nơi trang Chấm độ khớp lấy kết quả (S5-H04 · docs/api/match-single-jd.md).
// Có NEXT_PUBLIC_CV_API_URL: gọi POST /match/single-jd bằng JWT người dùng (body: toSingleJdBody).
// Chưa đặt biến này (máy dev chưa dựng API): dữ liệu mẫu lib/match-single-mock.ts như S5-H02.
// Lỗi: singleMatchErrorFromHttp (lib/match-errors.ts), dùng chung bảng lỗi với Top N.
import { toSingleJdBody, type JdInput } from "./match-jd.ts";
import { matchError, singleMatchErrorFromHttp, type MatchError, type Simulation } from "./match-errors.ts";
import type { SingleMatchResponse } from "./match-single.ts";
import { mockSingleMatch } from "./match-single-mock.ts";
import { MATCH_API_URL, type MatchAuth } from "./match-source.ts";

export type SingleOutcome =
  | { ok: true; data: SingleMatchResponse; source: "mock" | "api"; elapsedMs: number }
  | { ok: false; error: MatchError };

/**
 * Chấm một JD lâu hơn Top N: phải đọc file, tách section, trích kỹ năng (có thể gọi AI khi từ điển bắt < 3
 * kỹ năng), vector hóa JD. Cộng thời gian Render thức dậy, 30 giây như Top N là quá sát.
 */
export const SINGLE_TIMEOUT_MS = 45_000;

const MOCK_DELAY_MS = 700;
const MOCK_SLOW_MS = 7_000;

export type FetchSingleOptions = {
  signal?: AbortSignal;
  cvConfirmed: boolean;
  /** Giả lập lỗi (?gia-lap=…, S4-H03); trang chỉ truyền ở lần chấm đầu. */
  simulate?: Simulation | null;
  /** Không có auth hoặc không có URL API thì dùng dữ liệu mẫu. */
  auth?: MatchAuth;
  apiUrl?: string;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
};

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason);
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(signal.reason);
    });
  });
}

export async function fetchSingleMatch(cvId: string, input: JdInput, opts: FetchSingleOptions): Promise<SingleOutcome> {
  const { signal, simulate, auth } = opts;
  const apiUrl = opts.apiUrl ?? MATCH_API_URL;
  const started = Date.now();

  if (simulate && simulate !== "slow") {
    await wait(MOCK_DELAY_MS, signal);
    return { ok: false, error: matchError(simulate) };
  }
  if (simulate === "slow") await wait(MOCK_SLOW_MS, signal);

  if (!apiUrl || !auth) {
    if (simulate !== "slow") await wait(MOCK_DELAY_MS, signal);
    return { ok: true, data: mockSingleMatch(cvId, input, { cvConfirmed: opts.cvConfirmed }), source: "mock", elapsedMs: Date.now() - started };
  }

  const out = await callSingleApi(cvId, input, { ...opts, apiUrl, auth });
  return out.ok ? { ...out, elapsedMs: Date.now() - started } : out;
}

/** POST /match/single-jd. 401 thì làm mới phiên rồi gửi lại đúng một lần. Hết giờ / mất mạng đổi thành lỗi. */
async function callSingleApi(
  cvId: string,
  input: JdInput,
  opts: FetchSingleOptions & { apiUrl: string; auth: MatchAuth },
): Promise<SingleOutcome> {
  const { signal, auth, apiUrl } = opts;
  const doFetch = opts.fetchImpl ?? fetch;

  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, opts.timeoutMs ?? SINGLE_TIMEOUT_MS);
  const onAbort = () => ctrl.abort(signal?.reason);
  signal?.addEventListener("abort", onAbort);
  if (signal?.aborted) onAbort();

  const post = (token: string) => {
    if (ctrl.signal.aborted) return Promise.reject(ctrl.signal.reason ?? new Error("aborted"));
    // Dựng body mỗi lần gửi: FormData của lần trước có thể đã bị đọc.
    const body = toSingleJdBody(cvId, input);
    const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
    if ("json" in body) headers["Content-Type"] = "application/json"; // multipart: để trình duyệt tự đặt boundary
    return doFetch(`${apiUrl}/match/single-jd`, {
      method: "POST",
      headers,
      body: "json" in body ? JSON.stringify(body.json) : body.form,
      signal: ctrl.signal,
    });
  };

  try {
    let token = await auth.token();
    if (!token) return { ok: false, error: matchError("unauthorized") };
    let res = await post(token);
    if (res.status === 401) {
      token = await auth.refresh();
      if (!token) return { ok: false, error: matchError("unauthorized") };
      res = await post(token);
    }
    const body: unknown = await res.json().catch(() => null);
    if (!res.ok) return { ok: false, error: singleMatchErrorFromHttp(res.status, body) };
    if (!isSingleResponse(body)) return { ok: false, error: matchError("unknown") };
    return { ok: true, data: normalize(body), source: "api", elapsedMs: 0 };
  } catch (err) {
    if (signal?.aborted) throw err; // trang đã bỏ lượt này
    return { ok: false, error: matchError(timedOut ? "timeout" : "network") };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }
}

/** Kiểm vừa đủ để không vỡ trang nếu API trả sai dạng (schema: src/api/match_single.py). */
function isSingleResponse(body: unknown): body is SingleMatchResponse {
  if (!body || typeof body !== "object") return false;
  const b = body as Partial<SingleMatchResponse>;
  return typeof b.score === "number" && !!b.components && typeof b.components === "object" && !!b.job;
}

/** Điền mặc định cho trường có thể thiếu ở bản API cũ, để trang không phải kiểm từng chỗ. */
function normalize(b: SingleMatchResponse): SingleMatchResponse {
  return {
    ...b,
    warnings: b.warnings ?? [],
    skills_matched: b.skills_matched ?? [],
    skills_missing: b.skills_missing ?? [],
    gap: { missing: b.gap?.missing ?? [], weak: b.gap?.weak ?? [], strong: b.gap?.strong ?? [] },
    weights_used: b.weights_used ?? {},
    explanation: b.explanation ?? "",
    job: { ...b.job, provinces: b.job.provinces ?? [] },
  };
}
