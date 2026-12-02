// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  explainError,
  explanationHeadings,
  reportExplanation,
  requestExplanation,
  sourceLabel,
  type Explanation,
} from "./explain.ts";

const BODY: Explanation = {
  request_id: 77,
  rank: 3,
  audience: "seeker",
  fit: "Bạn có 5 năm kinh nghiệm, đủ mức 3 năm tin yêu cầu, và CV có bằng chứng dùng Python.",
  improve: "Apache Spark là kỹ năng bắt buộc mà CV chưa thể hiện.",
  text: "…",
  source: "llm",
  reason: null,
  model: "gemini-3.5-flash-lite",
  prompt_version: "explain-v5",
  cached: false,
  cache: null,
};
const auth = (tokens: (string | null)[]) => {
  const list = [...tokens];
  return { token: async () => list.shift() ?? null, refresh: async () => list.shift() ?? null };
};
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

test("giải thích: gọi POST /explain với JWT, chỉ gửi request_id + rank", async () => {
  const calls: { url: string; init: RequestInit }[] = [];
  const fetchImpl = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return json(200, BODY);
  }) as unknown as typeof fetch;
  const r = await requestExplanation(77, 3, auth(["jwt"]), { apiUrl: "https://api.test", fetchImpl });
  assert.equal(r.ok, true);
  assert.equal(r.ok && r.data.fit, BODY.fit);
  assert.equal(calls[0].url, "https://api.test/explain");
  assert.equal((calls[0].init.headers as Record<string, string>).Authorization, "Bearer jwt");
  assert.deepEqual(JSON.parse(calls[0].init.body as string), { request_id: 77, rank: 3 });
});

test("giải thích: 401 → xin token mới, gọi lại 1 lần", async () => {
  const seen: string[] = [];
  const fetchImpl = (async (_: string, init: RequestInit) => {
    const t = (init.headers as Record<string, string>).Authorization;
    seen.push(t);
    return t === "Bearer old" ? json(401, { error: "unauthorized" }) : json(200, BODY);
  }) as unknown as typeof fetch;
  const r = await requestExplanation(77, 3, auth(["old", "new"]), { apiUrl: "https://api.test", fetchImpl });
  assert.equal(r.ok, true);
  assert.deepEqual(seen, ["Bearer old", "Bearer new"]);
});

test("giải thích: lỗi API / mạng / hết giờ đổi sang câu tiếng Việt, không ném lỗi", async () => {
  const api = (status: number, body: unknown) => (async () => json(status, body)) as unknown as typeof fetch;
  const o = { apiUrl: "https://api.test" };
  const r404 = await requestExplanation(1, 1, auth(["t"]), { ...o, fetchImpl: api(404, { error: "not_found" }) });
  assert.deepEqual(r404.ok ? null : [r404.code, r404.retry], ["not_found", false]);
  const r429 = await requestExplanation(1, 1, auth(["t"]), { ...o, fetchImpl: api(429, {}) });
  assert.deepEqual(r429.ok ? null : [r429.code, r429.retry], ["rate_limited", true]);
  const down = (async () => {
    throw new Error("offline");
  }) as unknown as typeof fetch;
  const rNet = await requestExplanation(1, 1, auth(["t"]), { ...o, fetchImpl: down });
  assert.equal(rNet.ok ? null : rNet.code, "network_error");
  const slow = ((_: string, init: RequestInit) =>
    new Promise((_r, reject) => init.signal?.addEventListener("abort", () => reject(new Error("abort"))))) as unknown as typeof fetch;
  const rSlow = await requestExplanation(1, 1, auth(["t"]), { ...o, fetchImpl: slow, timeoutMs: 20 });
  assert.equal(rSlow.ok ? null : rSlow.code, "timeout");
  const rNoTok = await requestExplanation(1, 1, auth([null]), o);
  assert.equal(rNoTok.ok ? null : rNoTok.code, "unauthorized");
  const rNoApi = await requestExplanation(1, 1, auth(["t"]), { apiUrl: "" });
  assert.equal(rNoApi.ok ? null : rNoApi.code, "api_not_configured");
  assert.match(explainError("lạ").message, /thử lại/);
});

test("nhãn nguồn và tiêu đề theo người đọc", () => {
  assert.match(sourceLabel({ source: "llm", reason: null }), /AI viết/);
  assert.match(sourceLabel({ source: "cache", reason: null }), /AI viết/);
  assert.match(sourceLabel({ source: "template", reason: "busy" }), /AI đang bận/);
  assert.match(sourceLabel({ source: "template", reason: "no_skills" }), /^Tóm tắt tự động/);
  assert.equal(explanationHeadings("hr").improve, "Nên hỏi thêm khi phỏng vấn");
  assert.equal(explanationHeadings("seeker").fit, "Vì sao việc này hợp với bạn");
});

test("Giải thích này sai: gửi câu + nguồn + góp ý đã cắt, phân biệt lần đầu / cập nhật", async () => {
  const calls: { fn: string; args: Record<string, unknown> }[] = [];
  const rpc = async (fn: string, args: Record<string, unknown>) => {
    calls.push({ fn, args });
    return { data: { status: calls.length === 1 ? "saved" : "updated" }, error: null };
  };
  assert.deepEqual(await reportExplanation(rpc, BODY, "  sai rồi  "), { ok: true, status: "saved" });
  assert.deepEqual(await reportExplanation(rpc, BODY, " ".repeat(3)), { ok: true, status: "updated" });
  assert.equal(calls[0].fn, "report_explanation");
  assert.deepEqual(calls[0].args, {
    p_request_id: 77,
    p_rank: 3,
    p_text: BODY.text,
    p_meta: { source: "llm", model: "gemini-3.5-flash-lite", prompt_version: "explain-v5" },
    p_comment: "sai rồi",
  });
  assert.equal(calls[1].args.p_comment, null);
  const long = await reportExplanation(rpc, BODY, "x".repeat(900));
  assert.equal(long.ok, true);
  assert.equal((calls[2].args.p_comment as string).length, 500);
  const denied = async () => ({ data: null, error: { code: "P0002", message: "not found" } });
  const r = await reportExplanation(denied, BODY, "");
  assert.equal(r.ok, false);
  assert.match(r.ok ? "" : r.message, /không còn hoặc không thuộc/);
});
