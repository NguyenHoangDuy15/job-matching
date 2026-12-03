// Bộ lọc xóa PII, token, cookie, nội dung CV/JD và signed URL trước khi gửi event lên Sentry (S7-T05).
// Hàm thuần không phụ thuộc SDK ngoài để chạy trực tiếp trong node --test và mọi runtime (client/server/edge).

export const REDACTED = "[REDACTED]";

const SENSITIVE_HEADERS = new Set([
  "authorization",
  "cookie",
  "set-cookie",
  "apikey",
  "x-api-key",
  "x-supabase-auth",
  "proxy-authorization",
]);

const SENSITIVE_KEYS = new Set([
  "password",
  "confirm",
  "token",
  "access_token",
  "refresh_token",
  "secret",
  "apikey",
  "api_key",
  "cookie",
  "cookies",
  "authorization",
  "email",
  "phone",
  "phone_number",
  "signed_url",
  "signedurl",
  "text_redacted",
  "cv_text",
  "jd_text",
  "raw_text",
  "description",
  "description_html",
  "cf-turnstile-response",
]);

const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const PHONE_RE = /(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){8,10}(?!\d)/g;
const BEARER_RE = /\bBearer\s+[A-Za-z0-9._\-+/=]+/gi;
const JWT_RE = /\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b/g;
const SIGNED_URL_TOKEN_RE = /([?&](?:token|apikey|key|sig|signature)=)[^&\s]+/gi;

/** Che email, SĐT, Bearer/JWT và query token trong chuỗi. */
export function scrubText(value: string): string {
  if (!value) return value;
  return value
    .replace(BEARER_RE, `Bearer ${REDACTED}`)
    .replace(JWT_RE, REDACTED)
    .replace(SIGNED_URL_TOKEN_RE, `$1${REDACTED}`)
    .replace(EMAIL_RE, REDACTED)
    .replace(PHONE_RE, REDACTED);
}

function scrubValue(val: unknown, depth = 0): unknown {
  if (depth > 6) return val;
  if (typeof val === "string") return scrubText(val);
  if (Array.isArray(val)) return val.map((item) => scrubValue(item, depth + 1));
  if (val && typeof val === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(val as Record<string, unknown>)) {
      out[k] = SENSITIVE_KEYS.has(k.toLowerCase()) ? REDACTED : scrubValue(v, depth + 1);
    }
    return out;
  }
  return val;
}

/** Chuẩn hóa tỉ lệ sample trace nằm trong [0, 0.1] để tránh tốn quota Sentry. */
export function clampTraceSampleRate(raw: string | undefined, fallback = 0.05): number {
  if (!raw || !raw.trim()) return fallback;
  const n = Number(raw);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(0, Math.min(0.1, n));
}

/** Hook beforeSend cho Sentry client/server/edge: loại bỏ toàn bộ PII và secret. */
export function scrubSentryEvent<T extends Record<string, unknown>>(event: T): T {
  const e = event as Record<string, unknown>;
  const req = e.request;
  if (req && typeof req === "object") {
    const r = req as Record<string, unknown>;
    if (r.headers && typeof r.headers === "object") {
      const cleanHeaders: Record<string, string> = {};
      for (const [k, v] of Object.entries(r.headers as Record<string, unknown>)) {
        cleanHeaders[k] = SENSITIVE_HEADERS.has(k.toLowerCase())
          ? REDACTED
          : scrubText(String(v ?? ""));
      }
      r.headers = cleanHeaders;
    }
    if ("cookies" in r) r.cookies = REDACTED;
    if ("env" in r) r.env = REDACTED;
    if (typeof r.query_string === "string") r.query_string = scrubText(r.query_string);
    if (typeof r.url === "string") r.url = scrubText(r.url);
    if ("data" in r) r.data = scrubValue(r.data);
  }

  const user = e.user;
  if (user && typeof user === "object") {
    const u = user as Record<string, unknown>;
    e.user = u.id ? { id: String(u.id) } : {};
  }

  const exc = e.exception;
  if (exc && typeof exc === "object") {
    const values = (exc as Record<string, unknown>).values;
    if (Array.isArray(values)) {
      for (const item of values) {
        if (item && typeof item === "object" && typeof (item as Record<string, unknown>).value === "string") {
          (item as Record<string, unknown>).value = scrubText(
            (item as Record<string, unknown>).value as string,
          );
        }
      }
    }
  }

  if (typeof e.message === "string") {
    e.message = scrubText(e.message);
  }
  if (e.extra && typeof e.extra === "object") {
    e.extra = scrubValue(e.extra);
  }
  if (e.contexts && typeof e.contexts === "object") {
    e.contexts = scrubValue(e.contexts);
  }

  const crumbs = e.breadcrumbs;
  if (Array.isArray(crumbs)) {
    for (const c of crumbs) {
      if (c && typeof c === "object") {
        const cr = c as Record<string, unknown>;
        if (typeof cr.message === "string") cr.message = scrubText(cr.message);
        if (cr.data && typeof cr.data === "object") cr.data = scrubValue(cr.data);
      }
    }
  }

  return event;
}
