import { test } from "node:test";
import assert from "node:assert/strict";
import {
  adminSourceErrorMessage,
  dispatchCrawlWorkflow,
  nextPollDelayMs,
  parseSourceId,
} from "./sources.ts";

test("parseSourceId và adminSourceErrorMessage: map đủ lỗi nguồn tắt, đang chạy, cooldown, quyền", () => {
  assert.equal(parseSourceId("2"), 2);
  assert.equal(parseSourceId("0"), null);
  assert.equal(parseSourceId("abc"), null);

  assert.equal(adminSourceErrorMessage({ code: "42501" }).status, 403);
  assert.equal(adminSourceErrorMessage({ code: "P0002" }).status, 404);
  const disabled = adminSourceErrorMessage({ code: "22023", message: "source is disabled" });
  assert.equal(disabled.status, 400);
  assert.match(disabled.message, /đang tắt/);

  const active = adminSourceErrorMessage({ code: "23505", message: "crawl run already active" });
  assert.equal(active.status, 409);
  assert.match(active.message, /đang chạy/);

  const cooldown = adminSourceErrorMessage({ code: "23505", message: "crawl cooldown active" });
  assert.equal(cooldown.status, 409);
  assert.match(cooldown.message, /10 phút/);
});

test("dispatchCrawlWorkflow: thiếu token trả not_configured, không gọi fetch", async () => {
  let called = false;
  const res = await dispatchCrawlWorkflow({
    sourceCode: "itviec",
    runId: 12,
    token: "",
    fetchImpl: (async () => {
      called = true;
      return new Response(null, { status: 204 });
    }) as typeof fetch,
  });
  assert.equal(res.ok, false);
  if (!res.ok) assert.equal(res.code, "not_configured");
  assert.equal(called, false);
});

test("dispatchCrawlWorkflow: gọi đúng endpoint workflow_dispatch crawl-daily.yml kèm run_id", async () => {
  let seenUrl = "";
  let seenBody = "";
  let seenAuth = "";

  const res = await dispatchCrawlWorkflow({
    sourceCode: "itviec",
    runId: 45,
    token: "ghp_secret_test",
    repo: "NguyenHoangDuy15/job-matching",
    ref: "main",
    fetchImpl: (async (url: string | URL | Request, init?: RequestInit) => {
      seenUrl = String(url);
      seenBody = String(init?.body ?? "");
      seenAuth = (init?.headers as Record<string, string>).Authorization;
      return new Response(null, { status: 204 });
    }) as typeof fetch,
  });

  assert.equal(res.ok, true);
  assert.equal(
    seenUrl,
    "https://api.github.com/repos/NguyenHoangDuy15/job-matching/actions/workflows/crawl-daily.yml/dispatches",
  );
  assert.equal(seenAuth, "Bearer ghp_secret_test");
  assert.deepEqual(JSON.parse(seenBody), {
    ref: "main",
    inputs: { sources: "itviec", max_jobs: "150", run_id: "45" },
  });
});

test("dispatchCrawlWorkflow: lỗi 403/500 trả thông báo an toàn, không lộ token hay response gốc", async () => {
  const authErr = await dispatchCrawlWorkflow({
    sourceCode: "itviec",
    runId: 46,
    token: "ghp_never_leak",
    fetchImpl: (async () =>
      new Response("secret internal github trace", { status: 403 })) as typeof fetch,
  });
  assert.equal(authErr.ok, false);
  if (!authErr.ok) {
    assert.equal(authErr.code, "auth_failed");
    assert.equal(authErr.message.includes("ghp_never_leak"), false);
    assert.equal(authErr.message.includes("internal github trace"), false);
  }

  const srvErr = await dispatchCrawlWorkflow({
    sourceCode: "itviec",
    runId: 47,
    token: "ghp_never_leak",
    fetchImpl: (async () => new Response("boom", { status: 502 })) as typeof fetch,
  });
  assert.equal(srvErr.ok, false);
  if (!srvErr.ok) {
    assert.equal(srvErr.code, "github_error");
    assert.equal(srvErr.reason, "github_http_502");
  }
});

test("nextPollDelayMs: tăng dần backoff và chạm trần 30 giây", () => {
  assert.equal(nextPollDelayMs(0), 5_000);
  assert.equal(nextPollDelayMs(1), 10_000);
  assert.equal(nextPollDelayMs(2), 15_000);
  assert.equal(nextPollDelayMs(3), 30_000);
  assert.equal(nextPollDelayMs(10), 30_000);
});
