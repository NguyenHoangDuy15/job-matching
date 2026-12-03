import { test } from "node:test";
import assert from "node:assert/strict";
import {
  REDACTED,
  clampTraceSampleRate,
  scrubSentryEvent,
  scrubText,
} from "./sentry-scrub.ts";

test("scrubText: xóa email, SĐT, Bearer/JWT và query token signed URL", () => {
  const fakeJwt = ["eyJ" + "a".repeat(12), "b".repeat(12), "c".repeat(12)].join(".");
  const input =
    `User a.b@congty.vn SĐT 0912.345.678 Bearer ${fakeJwt} ` +
    "https://x.supabase.co/storage/v1/object/sign/cvs/a.pdf?token=secret_tok&download=1";
  const out = scrubText(input);
  assert.equal(out.includes("a.b@congty.vn"), false);
  assert.equal(out.includes("0912.345.678"), false);
  assert.equal(out.includes(fakeJwt), false);
  assert.equal(out.includes("secret_tok"), false);
  assert.equal(out.includes("download=1"), true);
});

test("scrubSentryEvent: xóa Authorization/Cookie, user PII và nội dung CV/JD", () => {
  const event = scrubSentryEvent({
    message: "Lỗi cho hr@company.vn",
    user: { id: "u-1", email: "hr@company.vn", ip_address: "203.0.113.1" },
    request: {
      url: "https://jobmatch.vn/tep?token=abc",
      cookies: "sb=123",
      headers: {
        Authorization: "Bearer secret",
        Cookie: "sb=123",
        "User-Agent": "Chrome",
      },
      data: {
        cv_id: "cv-1",
        text_redacted: "CV content",
        jd_text: "JD content",
        password: "my-password",
      },
    },
    exception: { values: [{ value: "Failed 0987654321" }] },
  });

  assert.deepEqual(event.user, { id: "u-1" });
  assert.equal(event.request.headers.Authorization, REDACTED);
  assert.equal(event.request.headers.Cookie, REDACTED);
  assert.equal(event.request.headers["User-Agent"], "Chrome");
  assert.equal(event.request.cookies, REDACTED);
  assert.equal(event.request.data.cv_id, "cv-1");
  assert.equal(event.request.data.text_redacted, REDACTED);
  assert.equal(event.request.data.jd_text, REDACTED);
  assert.equal(event.request.data.password, REDACTED);
  assert.equal(event.message.includes("hr@company.vn"), false);
  assert.equal(event.exception.values[0].value.includes("0987654321"), false);
});

test("clampTraceSampleRate: giới hạn chặt trong [0, 0.1]", () => {
  assert.equal(clampTraceSampleRate(undefined), 0.05);
  assert.equal(clampTraceSampleRate("0.5"), 0.1);
  assert.equal(clampTraceSampleRate("-1"), 0);
  assert.equal(clampTraceSampleRate("0.02"), 0.02);
});
