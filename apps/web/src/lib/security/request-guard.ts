import { headers } from "next/headers";
import { getClientIp } from "./client-ip";
import {
  hitRateLimit,
  rateLimitedMessage,
  ruleFor,
  type RateBucket,
  type RateLimitRpc,
} from "./rate-limit";
import { TURNSTILE_FIELD, allowedHostnames, verifyTurnstile } from "./turnstile";

// Lớp bảo vệ dùng chung cho server action đăng ký/đăng nhập (S7-T04):
//   1. Rate limit theo IP chuẩn hóa qua api.rate_limit_hit (dùng chung nhiều instance).
//   2. (tùy chọn) Xác minh Turnstile ở server cho đăng ký.
// Server-only: không import từ Client Component.

export type GuardResult = { ok: true } | { ok: false; error: string };

type RpcCapable = { schema(name: "api"): { rpc(fn: string, args: Record<string, unknown>): PromiseLike<unknown> } };

export async function guardRequest(opts: {
  bucket: RateBucket;
  supabase: RpcCapable;
  /** Có giá trị = bắt buộc xác minh Turnstile với action này. */
  turnstileAction?: string;
  formData?: FormData;
}): Promise<GuardResult> {
  const h = await headers();
  const env = process.env;
  const ip = getClientIp(h, {
    CLIENT_IP_HEADER: env.CLIENT_IP_HEADER,
    TRUST_X_FORWARDED_FOR: env.TRUST_X_FORWARDED_FOR,
  });

  const rpc: RateLimitRpc = (name, args) =>
    opts.supabase.schema("api").rpc(name, args) as ReturnType<RateLimitRpc>;
  const decision = await hitRateLimit(rpc, opts.bucket, ip, ruleFor(opts.bucket, env));
  if (!decision.allowed) {
    return { ok: false, error: rateLimitedMessage(decision.retryAfterS) };
  }

  if (opts.turnstileAction) {
    const token = opts.formData?.get(TURNSTILE_FIELD);
    const result = await verifyTurnstile({
      token: typeof token === "string" ? token : null,
      secret: env.TURNSTILE_SECRET_KEY,
      expectedAction: opts.turnstileAction,
      allowedHostnames: allowedHostnames(
        env.TURNSTILE_ALLOWED_HOSTNAMES,
        h.get("x-forwarded-host") ?? h.get("host"),
      ),
      remoteIp: ip.includes("/") ? null : ip,
      production: env.NODE_ENV === "production",
      disabled: env.TURNSTILE_DISABLED === "true",
    });
    if (!result.ok) {
      console.error(`[turnstile] action=${opts.turnstileAction} reason=${result.reason}`);
      return { ok: false, error: result.message };
    }
  }

  return { ok: true };
}
