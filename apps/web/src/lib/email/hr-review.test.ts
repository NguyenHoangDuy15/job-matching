import assert from "node:assert/strict";
import { test } from "node:test";
import { buildHrReviewEmail, escapeHtml, sendHrReviewEmail } from "./hr-review.ts";

const BASE = { companyName: "Công ty A", fullName: "Nguyễn Văn A", siteUrl: "https://jobmatch.vn/" };
const ENV = { apiKey: "re_test", from: "JobMatch <onboarding@resend.dev>" };

test("escapeHtml thoát ký tự đặc biệt", () => {
  assert.equal(escapeHtml(`<b>A&B</b> "x" 'y'`), "&lt;b&gt;A&amp;B&lt;/b&gt; &quot;x&quot; &#39;y&#39;");
});

test("email duyệt: tiêu đề, link /hr bỏ dấu / thừa, ghi chú tuỳ chọn", () => {
  const mail = buildHrReviewEmail({ ...BASE, approve: true });
  assert.equal(mail.subject, "Yêu cầu nhà tuyển dụng của Công ty A đã được duyệt");
  assert.match(mail.text, /^Chào Nguyễn Văn A,/);
  assert.ok(mail.text.includes("https://jobmatch.vn/hr"));
  assert.ok(!mail.text.includes("jobmatch.vn//hr"));
  assert.ok(!mail.text.includes("Ghi chú"));
  assert.ok(mail.text.endsWith("JobMatch"));

  const withNote = buildHrReviewEmail({ ...BASE, approve: true, note: "Chào mừng" });
  assert.ok(withNote.text.includes("Ghi chú của quản trị viên: Chào mừng"));
  assert.ok(withNote.html.includes("Ghi chú của quản trị viên: Chào mừng"));
});

test("email từ chối: lý do mặc định khi không có ghi chú", () => {
  const mail = buildHrReviewEmail({ ...BASE, approve: false, fullName: null });
  assert.equal(mail.subject, "Yêu cầu nhà tuyển dụng của Công ty A chưa được duyệt");
  assert.match(mail.text, /^Chào bạn,/);
  assert.ok(mail.text.includes("Lý do: Quản trị viên không để lại ghi chú."));

  const withNote = buildHrReviewEmail({ ...BASE, approve: false, note: "  Website không hợp lệ " });
  assert.ok(withNote.text.includes("Lý do: Website không hợp lệ"));
});

test("HTML thoát dữ liệu người dùng nhập", () => {
  const mail = buildHrReviewEmail({ ...BASE, approve: false, companyName: "<b>A&B</b>", note: "<script>" });
  assert.ok(mail.html.includes("&lt;b&gt;A&amp;B&lt;/b&gt;"));
  assert.ok(mail.html.includes("&lt;script&gt;"));
  assert.ok(!mail.html.includes("<script>"));
});

test("bỏ qua khi chưa cấu hình Resend, không gọi fetch", async () => {
  let called = false;
  const fakeFetch = (async () => {
    called = true;
    return new Response("{}");
  }) as typeof fetch;
  const res = await sendHrReviewEmail("a@x.vn", { ...BASE, approve: true }, {}, fakeFetch);
  assert.deepEqual(res, { ok: false, skipped: true, error: "Chưa cấu hình RESEND_API_KEY / RESEND_FROM." });
  assert.equal(called, false);
});

test("gửi thành công trả id, gửi đúng header và body", async () => {
  let captured: { url: string; init?: RequestInit } | undefined;
  const fakeFetch = (async (url: string | URL | Request, init?: RequestInit) => {
    captured = { url: String(url), init };
    return new Response(JSON.stringify({ id: "msg_1" }), { status: 200 });
  }) as typeof fetch;
  const res = await sendHrReviewEmail("hr@a.vn", { ...BASE, approve: true }, ENV, fakeFetch);
  assert.deepEqual(res, { ok: true, id: "msg_1" });
  assert.equal(captured?.url, "https://api.resend.com/emails");
  assert.equal(captured?.init?.method, "POST");
  assert.equal((captured?.init?.headers as Record<string, string>).Authorization, "Bearer re_test");
  const body = JSON.parse(String(captured?.init?.body));
  assert.equal(body.to, "hr@a.vn");
  assert.equal(body.from, ENV.from);
  assert.equal(body.subject, "Yêu cầu nhà tuyển dụng của Công ty A đã được duyệt");
});

test("Resend trả lỗi HTTP", async () => {
  const fakeFetch = (async () => new Response("invalid from", { status: 422 })) as typeof fetch;
  const res = await sendHrReviewEmail("hr@a.vn", { ...BASE, approve: false }, ENV, fakeFetch);
  assert.deepEqual(res, { ok: false, error: "Resend trả 422: invalid from" });
});

test("lỗi mạng không ném ra ngoài", async () => {
  const fakeFetch = (async () => {
    throw new Error("network down");
  }) as typeof fetch;
  const res = await sendHrReviewEmail("hr@a.vn", { ...BASE, approve: true }, ENV, fakeFetch);
  assert.deepEqual(res, { ok: false, error: "network down" });
});
