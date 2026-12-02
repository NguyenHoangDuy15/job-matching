// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { requestCvParse } from "./cv-parse-trigger.ts";

const BATCH = "b1000000-0000-0000-0000-000000000001";

test("báo worker đọc lô: gọi đúng route với JWT, trả kết quả API", async () => {
  const calls: { url: string; init: RequestInit }[] = [];
  const fetchImpl = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Response(JSON.stringify({ dispatched: true, queued: 50 }), { status: 200 });
  }) as unknown as typeof fetch;
  const r = await requestCvParse(BATCH, "jwt-hr", { apiUrl: "https://api.test", fetchImpl });
  assert.deepEqual(r, { ok: true, dispatched: true, reason: undefined, queued: 50 });
  assert.equal(calls[0].url, `https://api.test/hr/cv-batches/${BATCH}/process`);
  assert.equal(calls[0].init.method, "POST");
  assert.equal((calls[0].init.headers as Record<string, string>).Authorization, "Bearer jwt-hr");
});

test("báo worker đọc lô: lỗi API / mạng / chưa cấu hình không ném lỗi", async () => {
  const err = (async () => new Response(JSON.stringify({ error: "batch_not_found" }), { status: 404 })) as unknown as typeof fetch;
  assert.deepEqual(await requestCvParse(BATCH, "t", { apiUrl: "https://api.test", fetchImpl: err }), {
    ok: false,
    status: 404,
    error: "batch_not_found",
  });
  const down = (async () => {
    throw new Error("offline");
  }) as unknown as typeof fetch;
  assert.deepEqual(await requestCvParse(BATCH, "t", { apiUrl: "https://api.test", fetchImpl: down }), {
    ok: false,
    status: null,
    error: "network_error",
  });
  assert.deepEqual(await requestCvParse(BATCH, "t", { apiUrl: "" }), {
    ok: false,
    status: null,
    error: "api_not_configured",
  });
});
