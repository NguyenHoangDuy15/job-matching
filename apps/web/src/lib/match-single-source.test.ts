// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { singleMatchErrorFromHttp } from "./match-errors.ts";
import { mockSingleMatch } from "./match-single-mock.ts";
import { fetchSingleMatch } from "./match-single-source.ts";

const API = "https://api.test";
const CV = "2f0c1d2e-3a4b-4c5d-8e9f-0a1b2c3d4e5f";
const JOB = "6b1e2f0c-1d2e-4a4b-8c5d-0a1b2c3d4e5f";
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const auth = (token: string | null, fresh: string | null = null) => ({ token: async () => token, refresh: async () => fresh });
const okBody = mockSingleMatch(CV, { kind: "job", publicId: JOB, title: "Backend" });

test("API thật: tin / văn bản gửi JSON, file gửi multipart không tự đặt Content-Type", async () => {
  const calls: { url: string; init: RequestInit }[] = [];
  const fetchImpl = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return json(200, okBody);
  }) as typeof fetch;
  const opts = { apiUrl: API, auth: auth("tok"), fetchImpl, cvConfirmed: true };

  const a = await fetchSingleMatch(CV, { kind: "job", publicId: JOB, title: "Backend" }, opts);
  assert.equal(a.ok && a.source, "api");
  assert.equal(calls[0].url, `${API}/match/single-jd`);
  const h0 = calls[0].init.headers as Record<string, string>;
  assert.equal(h0.Authorization, "Bearer tok");
  assert.equal(h0["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(String(calls[0].init.body)), { cv_id: CV, job_public_id: JOB });

  await fetchSingleMatch(CV, { kind: "text", text: "JD dán" }, opts);
  assert.deepEqual(JSON.parse(String(calls[1].init.body)), { cv_id: CV, jd_text: "JD dán" });

  const file = new File([new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d])], "JD.pdf", { type: "application/pdf" });
  await fetchSingleMatch(CV, { kind: "file", file }, opts);
  const h2 = calls[2].init.headers as Record<string, string>;
  assert.equal(h2["Content-Type"], undefined);
  assert.ok(calls[2].init.body instanceof FormData);
  assert.equal((calls[2].init.body as FormData).get("cv_id"), CV);
});

test("API thật: 401 thì làm mới phiên rồi gửi lại một lần (file dựng lại body)", async () => {
  const seen: string[] = [];
  const fetchImpl = (async (_u: string, init: RequestInit) => {
    const t = (init.headers as Record<string, string>).Authorization;
    seen.push(t);
    return t === "Bearer moi" ? json(200, okBody) : json(401, { error: "unauthorized" });
  }) as typeof fetch;
  const file = new File(["x"], "JD.docx");
  const out = await fetchSingleMatch(CV, { kind: "file", file }, { apiUrl: API, auth: auth("cu", "moi"), fetchImpl, cvConfirmed: true });
  assert.equal(out.ok, true);
  assert.deepEqual(seen, ["Bearer cu", "Bearer moi"]);

  const none = await fetchSingleMatch(CV, { kind: "text", text: "x" }, { apiUrl: API, auth: auth("cu", null), fetchImpl, cvConfirmed: true });
  assert.equal(!none.ok && none.error.code, "unauthorized");
});

test("lỗi riêng của chấm một tin: 404 tin, 413 file, 422 / 400 dùng message_vi; còn lại như Top N", () => {
  assert.equal(singleMatchErrorFromHttp(404, { error: "job_not_found" }).code, "job_not_found");
  assert.equal(singleMatchErrorFromHttp(404, { error: "cv_not_found" }).code, "cv_not_found");
  assert.equal(singleMatchErrorFromHttp(413, { error: "file_too_large" }).code, "file_too_large");
  const ocr = singleMatchErrorFromHttp(422, { error: "ocr_required", message_vi: "File là ảnh scan, hãy dán nội dung JD." });
  assert.equal(ocr.code, "jd_invalid");
  assert.equal(ocr.message, "File là ảnh scan, hãy dán nội dung JD.");
  assert.equal(ocr.retry, false);
  assert.match(singleMatchErrorFromHttp(400, { error: "bad_input" }).message, /không hợp lệ/);
  assert.equal(singleMatchErrorFromHttp(429, { error: "rate_limited" }).waitSeconds, 60);
  assert.equal(singleMatchErrorFromHttp(503, { error: "engine_warming" }).code, "engine_warming");
});

test("API thật: hết giờ, mất mạng, sai dạng, thiếu trường được điền mặc định; trang hủy thì bỏ", async () => {
  const run = (fetchImpl: typeof fetch, extra = {}) =>
    fetchSingleMatch(CV, { kind: "text", text: "x" }, { apiUrl: API, auth: auth("t"), fetchImpl, cvConfirmed: true, ...extra });
  const hang = ((_u: string, init: RequestInit) =>
    new Promise<Response>((_r, rej) => init.signal?.addEventListener("abort", () => rej(new Error("aborted"))))) as typeof fetch;

  const slow = await run(hang, { timeoutMs: 30 });
  assert.equal(!slow.ok && slow.error.code, "timeout");
  const net = await run((async () => Promise.reject(new TypeError("Failed to fetch"))) as typeof fetch);
  assert.equal(!net.ok && net.error.code, "network");
  const bad = await run((async () => json(200, { hello: 1 })) as typeof fetch);
  assert.equal(!bad.ok && bad.error.code, "unknown");

  const partial = { ...okBody, warnings: undefined, gap: undefined, job: { ...okBody.job, provinces: undefined } };
  const filled = await run((async () => json(200, partial)) as typeof fetch);
  assert.ok(filled.ok);
  assert.deepEqual(filled.ok && filled.data.warnings, []);
  assert.deepEqual(filled.ok && filled.data.gap, { missing: [], weak: [], strong: [] });
  assert.deepEqual(filled.ok && filled.data.job.provinces, []);

  const ctrl = new AbortController();
  const pending = run(hang, { signal: ctrl.signal });
  ctrl.abort();
  await assert.rejects(pending);
});

test("không có API / auth thì dữ liệu mẫu; giả lập lỗi trả lỗi", async () => {
  const mock = await fetchSingleMatch(CV, { kind: "job", publicId: JOB, title: "Backend" }, { cvConfirmed: true, apiUrl: "" });
  assert.equal(mock.ok && mock.source, "mock");
  const sim = await fetchSingleMatch(CV, { kind: "job", publicId: JOB, title: "Backend" }, { cvConfirmed: true, simulate: "rate_limited" });
  assert.equal(!sim.ok && sim.error.code, "rate_limited");
});
