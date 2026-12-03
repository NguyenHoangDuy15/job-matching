// Xác minh Cloudflare Turnstile ở SERVER cho đăng ký (S7-T04, US-33).
// - Luôn gọi siteverify bằng TURNSTILE_SECRET_KEY; không tin kết quả từ trình duyệt.
// - Token chỉ dùng được một lần: Cloudflare trả "timeout-or-duplicate" khi dùng lại / hết hạn.
// - Production: thiếu secret → từ chối (fail closed). Dev/test chỉ được bỏ qua khi đặt rõ
//   TURNSTILE_DISABLED=true VÀ NODE_ENV khác production (hoặc dùng test key của Cloudflare).
// - Không bao giờ ghi token / secret vào log hay thông báo lỗi.

export const TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify";
export const TURNSTILE_FIELD = "cf-turnstile-response";
export const TURNSTILE_TIMEOUT_MS = 5_000;
const MAX_TOKEN_LENGTH = 2048;

export type TurnstileFailure =
  | "missing_token"
  | "not_configured"
  | "invalid_token"
  | "expired_or_used"
  | "hostname_mismatch"
  | "action_mismatch"
  | "timeout"
  | "network_error"
  | "http_error";

export type TurnstileResult =
  | { ok: true; skipped?: boolean }
  | { ok: false; reason: TurnstileFailure; message: string };

const MESSAGES: Record<TurnstileFailure, string> = {
  missing_token: "Vui lòng hoàn thành ô xác minh bảo mật rồi thử lại.",
  not_configured: "Hệ thống xác minh bảo mật chưa được cấu hình. Liên hệ quản trị viên.",
  invalid_token: "Xác minh bảo mật không hợp lệ. Hãy tải lại ô xác minh và thử lại.",
  expired_or_used: "Xác minh bảo mật đã hết hạn hoặc đã được dùng. Hãy làm lại ô xác minh.",
  hostname_mismatch: "Xác minh bảo mật không khớp tên miền. Hãy tải lại trang và thử lại.",
  action_mismatch: "Xác minh bảo mật không khớp thao tác. Hãy tải lại trang và thử lại.",
  timeout: "Không kết nối được dịch vụ xác minh bảo mật (quá thời gian). Hãy thử lại.",
  network_error: "Không kết nối được dịch vụ xác minh bảo mật. Hãy thử lại sau.",
  http_error: "Dịch vụ xác minh bảo mật đang gặp lỗi. Hãy thử lại sau.",
};

function fail(reason: TurnstileFailure): TurnstileResult {
  return { ok: false, reason, message: MESSAGES[reason] };
}

export type VerifyTurnstileParams = {
  token: string | null | undefined;
  secret: string | undefined;
  expectedAction: string;
  /** Danh sách hostname hợp lệ (chữ thường, không cổng). Rỗng = không kiểm hostname. */
  allowedHostnames?: readonly string[];
  remoteIp?: string | null;
  production: boolean;
  /** Chỉ có hiệu lực khi production = false. */
  disabled?: boolean;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
};

type SiteverifyBody = {
  success?: boolean;
  hostname?: string;
  action?: string;
  "error-codes"?: string[];
};

export async function verifyTurnstile(params: VerifyTurnstileParams): Promise<TurnstileResult> {
  const secret = (params.secret ?? "").trim();
  if (!secret) {
    if (!params.production && params.disabled) return { ok: true, skipped: true };
    return fail("not_configured");
  }

  const token = (params.token ?? "").trim();
  if (!token || token.length > MAX_TOKEN_LENGTH) return fail("missing_token");

  const form = new URLSearchParams();
  form.set("secret", secret);
  form.set("response", token);
  if (params.remoteIp && params.remoteIp !== "unknown") form.set("remoteip", params.remoteIp);

  const doFetch = params.fetchImpl ?? fetch;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), params.timeoutMs ?? TURNSTILE_TIMEOUT_MS);

  let body: SiteverifyBody | null = null;
  try {
    const res = await doFetch(TURNSTILE_VERIFY_URL, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: form,
      signal: ctrl.signal,
    });
    if (!res.ok) return fail("http_error");
    body = (await res.json().catch(() => null)) as SiteverifyBody | null;
  } catch (err) {
    return fail(err instanceof Error && err.name === "AbortError" ? "timeout" : "network_error");
  } finally {
    clearTimeout(timer);
  }

  if (!body || body.success !== true) {
    const codes = body?.["error-codes"] ?? [];
    return fail(codes.includes("timeout-or-duplicate") ? "expired_or_used" : "invalid_token");
  }

  // Production: bắt buộc khớp action; dev/test (test key) chỉ kiểm khi Cloudflare có trả action
  const gotAction = body.action ?? "";
  if (params.production ? gotAction !== params.expectedAction : gotAction && gotAction !== params.expectedAction) {
    return fail("action_mismatch");
  }

  const allowed = (params.allowedHostnames ?? []).map((h) => h.toLowerCase());
  if (params.production && allowed.length > 0) {
    const gotHost = (body.hostname ?? "").toLowerCase();
    if (!allowed.includes(gotHost)) return fail("hostname_mismatch");
  }

  return { ok: true };
}

/** Tên miền (không cổng, chữ thường) từ header Host / X-Forwarded-Host. */
export function hostnameFromHost(host: string | null | undefined): string {
  if (!host) return "";
  const first = host.split(",")[0].trim().toLowerCase();
  if (first.startsWith("[")) return first.slice(0, first.indexOf("]") + 1);
  return first.split(":")[0];
}

/** Danh sách hostname chấp nhận: TURNSTILE_ALLOWED_HOSTNAMES (phẩy) nếu có, nếu không dùng Host hiện tại. */
export function allowedHostnames(envList: string | undefined, host: string | null | undefined): string[] {
  const fromEnv = (envList ?? "")
    .split(",")
    .map((h) => h.trim().toLowerCase())
    .filter(Boolean);
  if (fromEnv.length > 0) return fromEnv;
  const current = hostnameFromHost(host);
  return current ? [current] : [];
}
