import { test } from "node:test";
import assert from "node:assert/strict";
import {
  allowedHostnames,
  hostnameFromHost,
  verifyTurnstile,
  type VerifyTurnstileParams,
} from "./turnstile.ts";
import { UNKNOWN_IP, getClientIp, normalizeIp } from "./client-ip.ts";
import {
  DEFAULT_RULES,
  hitRateLimit,
  rateLimitedMessage,
  ruleFor,
  type RateLimitRpc,
} from "./rate-limit.ts";

function cf(body: unknown, status = 200): typeof fetch {
  return (async () =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    })) as typeof fetch;
}

const base: VerifyTurnstileParams = {
  token: "tok",
  secret: "sec",
  expectedAction: "signup",
  allowedHostnames: ["jobmatch.vn"],
  production: true,
};

test("turnstile: thiếu secret ở production → fail closed; dev chỉ bỏ qua khi bật rõ ràng", async () => {
  const prod = await verifyTurnstile({ ...base, secret: "" });
  assert.equal(prod.ok, false);
  if (!prod.ok) assert.equal(prod.reason, "not_configured");

  const prodDisabled = await verifyTurnstile({ ...base, secret: "", disabled: true });
  assert.equal(prodDisabled.ok, false); // production không bao giờ được tắt

  const devSilent = await verifyTurnstile({ ...base, secret: "", production: false });
  assert.equal(devSilent.ok, false); // dev không đặt TURNSTILE_DISABLED cũng bị chặn

  const devOff = await verifyTurnstile({ ...base, secret: "", production: false, disabled: true });
  assert.deepEqual(devOff, { ok: true, skipped: true });
});

test("turnstile: thiếu token / token sai / hết hạn hoặc đã dùng bị chặn", async () => {
  const missing = await verifyTurnstile({ ...base, token: "  ", fetchImpl: cf({ success: true }) });
  assert.equal(missing.ok === false && missing.reason, "missing_token");

  const bad = await verifyTurnstile({
    ...base,
    fetchImpl: cf({ success: false, "error-codes": ["invalid-input-response"] }),
  });
  assert.equal(bad.ok === false && bad.reason, "invalid_token");

  const reused = await verifyTurnstile({
    ...base,
    fetchImpl: cf({ success: false, "error-codes": ["timeout-or-duplicate"] }),
  });
  assert.equal(reused.ok === false && reused.reason, "expired_or_used");
});

test("turnstile: token hợp lệ khớp action + hostname; sai action / hostname bị chặn ở production", async () => {
  const good = await verifyTurnstile({
    ...base,
    fetchImpl: cf({ success: true, action: "signup", hostname: "jobmatch.vn" }),
  });
  assert.deepEqual(good, { ok: true });

  const wrongAction = await verifyTurnstile({
    ...base,
    fetchImpl: cf({ success: true, action: "hr_signup", hostname: "jobmatch.vn" }),
  });
  assert.equal(wrongAction.ok === false && wrongAction.reason, "action_mismatch");

  const wrongHost = await verifyTurnstile({
    ...base,
    fetchImpl: cf({ success: true, action: "signup", hostname: "evil.example" }),
  });
  assert.equal(wrongHost.ok === false && wrongHost.reason, "hostname_mismatch");
});

test("turnstile: gửi secret/response/remoteip dạng form, lỗi mạng và HTTP không lộ nội dung", async () => {
  let sent = "";
  await verifyTurnstile({
    ...base,
    remoteIp: "203.0.113.5",
    fetchImpl: (async (_url: string | URL | Request, init?: RequestInit) => {
      sent = String(init?.body);
      return new Response(JSON.stringify({ success: true, action: "signup", hostname: "jobmatch.vn" }));
    }) as typeof fetch,
  });
  const params = new URLSearchParams(sent);
  assert.equal(params.get("secret"), "sec");
  assert.equal(params.get("response"), "tok");
  assert.equal(params.get("remoteip"), "203.0.113.5");

  const http = await verifyTurnstile({ ...base, fetchImpl: cf({}, 500) });
  assert.equal(http.ok === false && http.reason, "http_error");

  const net = await verifyTurnstile({
    ...base,
    fetchImpl: (async () => {
      throw new Error("secret-leak tok");
    }) as typeof fetch,
  });
  assert.equal(net.ok === false && net.reason, "network_error");
  assert.equal(net.ok === false && net.message.includes("secret-leak"), false);
});

test("turnstile: hostnameFromHost và allowedHostnames", () => {
  assert.equal(hostnameFromHost("JobMatch.vn:3000"), "jobmatch.vn");
  assert.equal(hostnameFromHost("a.vn, b.vn"), "a.vn");
  assert.deepEqual(allowedHostnames("A.vn, b.vn", "x.vn"), ["a.vn", "b.vn"]);
  assert.deepEqual(allowedHostnames(undefined, "x.vn:443"), ["x.vn"]);
  assert.deepEqual(allowedHostnames("", null), []);
});

test("client-ip: ưu tiên header nền tảng, bỏ giá trị rác, không tin XFF mặc định", () => {
  const h = (map: Record<string, string>) => ({ get: (n: string) => map[n.toLowerCase()] ?? null });

  assert.equal(getClientIp(h({ "cf-connecting-ip": "198.51.100.4" })), "198.51.100.4");
  assert.equal(getClientIp(h({ "x-forwarded-for": "6.6.6.6" })), UNKNOWN_IP);
  assert.equal(getClientIp(h({ "cf-connecting-ip": "không-phải-ip", "x-real-ip": "10.1.2.3" })), "10.1.2.3");
  assert.equal(getClientIp(h({ "x-forwarded-for": "6.6.6.6, 203.0.113.9" }), { TRUST_X_FORWARDED_FOR: "1" }), "203.0.113.9");
  assert.equal(
    getClientIp(h({ "cf-connecting-ip": "1.1.1.1", "x-real-ip": "2.2.2.2" }), { CLIENT_IP_HEADER: "X-Real-IP" }),
    "2.2.2.2",
  );
});

test("client-ip: IPv6 gom /64, IPv4-mapped về IPv4, địa chỉ sai bị loại", () => {
  assert.equal(normalizeIp("2001:db8:1:2:aaaa:bbbb:cccc:dddd"), "2001:0db8:0001:0002::/64");
  assert.equal(normalizeIp("2001:db8::1"), "2001:0db8:0000:0000::/64");
  assert.equal(normalizeIp("::ffff:192.0.2.33"), "192.0.2.33");
  assert.equal(normalizeIp("999.1.1.1"), null);
  assert.equal(normalizeIp("1:2:3"), null);
  assert.equal(normalizeIp(""), null);
});

test("rate-limit: ruleFor dùng mặc định, cho ghi đè bằng env và nhân hệ số cho k6", () => {
  assert.deepEqual(ruleFor("auth_signup", {}), DEFAULT_RULES.auth_signup);
  assert.deepEqual(ruleFor("auth_signup", { RATE_LIMIT_AUTH_SIGNUP_MAX: "9", RATE_LIMIT_AUTH_SIGNUP_WINDOW_S: "120" }), {
    limit: 9,
    windowS: 120,
  });
  assert.equal(ruleFor("auth_signin", { RATE_LIMIT_MULTIPLIER: "10" }).limit, 200);
  assert.equal(ruleFor("auth_signin", { RATE_LIMIT_MULTIPLIER: "9999" }).limit, 1000);
  assert.equal(ruleFor("auth_signin", { RATE_LIMIT_AUTH_SIGNIN_MAX: "abc" }).limit, DEFAULT_RULES.auth_signin.limit);
});

test("rate-limit: hitRateLimit trả 429-style khi vượt, mở khi RPC lỗi và có log mã lỗi", async () => {
  const rule = { limit: 2, windowS: 60 };
  const calls: Record<string, unknown>[] = [];
  const blocked: RateLimitRpc = async (_n, args) => {
    calls.push(args);
    return { data: { allowed: false, retry_after_s: 41.2 }, error: null };
  };
  const out = await hitRateLimit(blocked, "auth_signup", "203.0.113.7", rule);
  assert.deepEqual(out, { allowed: false, retryAfterS: 42, degraded: false });
  assert.deepEqual(calls[0], { p_bucket: "auth_signup", p_subject: "203.0.113.7", p_limit: 2, p_window_s: 60 });

  const ok: RateLimitRpc = async () => ({ data: { allowed: true }, error: null });
  assert.equal((await hitRateLimit(ok, "auth_signin", "x", rule)).allowed, true);

  const logs: string[] = [];
  const broken: RateLimitRpc = async () => ({ data: null, error: { code: "PGRST202" } });
  const degraded = await hitRateLimit(broken, "auth_signin", "x", rule, (m) => logs.push(m));
  assert.deepEqual(degraded, { allowed: true, retryAfterS: 0, degraded: true });
  assert.equal(logs[0], "[rate-limit] bucket=auth_signin rpc_error=PGRST202");

  const thrown: RateLimitRpc = async () => {
    throw new Error("boom");
  };
  assert.equal((await hitRateLimit(thrown, "auth_signin", "x", rule, () => {})).degraded, true);

  assert.match(rateLimitedMessage(30), /30 giây/);
  assert.match(rateLimitedMessage(600), /10 phút/);
});
