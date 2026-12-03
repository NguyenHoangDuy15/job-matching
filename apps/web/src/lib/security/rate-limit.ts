// Rate limit dùng chung nhiều instance qua RPC api.rate_limit_hit (migration 0047, S7-T04).
// Ngưỡng cấu hình bằng biến môi trường; RATE_LIMIT_MULTIPLIER (1–100) để nới tạm cho k6 (S7-T06),
// không có đường bỏ qua cứng. Lỗi RPC → mở (degraded) nhưng luôn log mã lỗi để phát hiện.

export type RateBucket =
  | "auth_signup"
  | "hr_signup"
  | "auth_signin"
  | "auth_reset"
  | "admin_trigger";

export type RateRule = { limit: number; windowS: number };

export const DEFAULT_RULES: Record<RateBucket, RateRule> = {
  auth_signup: { limit: 5, windowS: 600 },
  hr_signup: { limit: 5, windowS: 600 },
  auth_signin: { limit: 20, windowS: 60 },
  auth_reset: { limit: 5, windowS: 600 },
  admin_trigger: { limit: 10, windowS: 60 },
};

type Env = Record<string, string | undefined>;

function intFrom(raw: string | undefined, min: number, max: number): number | null {
  if (raw === undefined || raw.trim() === "") return null;
  const n = Number.parseInt(raw, 10);
  return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : null;
}

/** Ngưỡng của một bucket: RATE_LIMIT_<BUCKET>_MAX / _WINDOW_S ghi đè mặc định, nhân RATE_LIMIT_MULTIPLIER. */
export function ruleFor(bucket: RateBucket, env: Env = {}): RateRule {
  const base = DEFAULT_RULES[bucket];
  const key = bucket.toUpperCase();
  const multiplier = intFrom(env.RATE_LIMIT_MULTIPLIER, 1, 100) ?? 1;
  const limit = intFrom(env[`RATE_LIMIT_${key}_MAX`], 1, 1000) ?? base.limit;
  const windowS = intFrom(env[`RATE_LIMIT_${key}_WINDOW_S`], 1, 3600) ?? base.windowS;
  return { limit: Math.min(1000, limit * multiplier), windowS };
}

export type RpcResult = { data: unknown; error: { code?: string | null; message?: string } | null };
export type RateLimitRpc = (name: string, args: Record<string, unknown>) => PromiseLike<RpcResult>;

export type RateDecision = { allowed: boolean; retryAfterS: number; degraded: boolean };

export async function hitRateLimit(
  rpc: RateLimitRpc,
  bucket: RateBucket,
  subject: string,
  rule: RateRule,
  log: (msg: string) => void = (m) => console.error(m),
): Promise<RateDecision> {
  try {
    const { data, error } = await rpc("rate_limit_hit", {
      p_bucket: bucket,
      p_subject: subject,
      p_limit: rule.limit,
      p_window_s: rule.windowS,
    });
    if (error) {
      log(`[rate-limit] bucket=${bucket} rpc_error=${error.code ?? "unknown"}`);
      return { allowed: true, retryAfterS: 0, degraded: true };
    }
    const out = (Array.isArray(data) ? data[0] : data) as {
      allowed?: boolean;
      retry_after_s?: number;
    } | null;
    if (out && out.allowed === false) {
      const retry = Number(out.retry_after_s);
      return {
        allowed: false,
        retryAfterS: Number.isFinite(retry) && retry > 0 ? Math.min(3600, Math.ceil(retry)) : rule.windowS,
        degraded: false,
      };
    }
    return { allowed: true, retryAfterS: 0, degraded: false };
  } catch {
    log(`[rate-limit] bucket=${bucket} rpc_exception`);
    return { allowed: true, retryAfterS: 0, degraded: true };
  }
}

export function rateLimitedMessage(retryAfterS: number): string {
  const minutes = Math.ceil(retryAfterS / 60);
  return retryAfterS >= 90
    ? `Bạn thao tác quá nhiều lần. Hãy thử lại sau khoảng ${minutes} phút.`
    : `Bạn thao tác quá nhanh. Hãy thử lại sau ${Math.max(1, retryAfterS)} giây.`;
}
