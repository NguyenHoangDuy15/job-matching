import { test } from "node:test";
import assert from "node:assert/strict";
import {
  EMPTY_FORM,
  addSkill,
  formFromJob,
  formFromParse,
  hasFormChanges,
  hrSaveJobErrorMessage,
  isAiSuggested,
  isLowConfidence,
  jdParseErrorFromHttp,
  parseJd,
  parseJobId,
  removeSkill,
  setSkillLevel,
  slugify,
  splitHighlight,
  suggestions,
  toSkillsPayload,
  toggleSkillLevel,
  validateJdForm,
  type FormSkill,
  type HrJobDetail,
  type JdParseResponse,
} from "./jd-parse.ts";

const API = "https://api.test";

function sample(over: Partial<JdParseResponse> = {}): JdParseResponse {
  return {
    source: "text",
    filename: null,
    title: "Backend Java",
    skills: [
      { skill_id: "java", name: "Java", level: "required", confidence: 0.95, extractor: "dict", evidence: { text: "3 năm Java", highlight: [6, 10] } },
      { skill_id: "docker", name: "Docker", level: "preferred", confidence: 0.5, extractor: "llm", evidence: null },
      { skill_id: "java", name: "Java", level: "preferred", confidence: 0.4, extractor: "llm", evidence: null },
    ],
    mentioned: [{ skill_id: "kafka", name: "Kafka" }, { skill_id: "java", name: "Java" }],
    years_exp_min: 3,
    years_exp_max: null,
    seniority: "middle",
    job_family: { id: 2, name: "Backend" },
    work_mode: "hybrid",
    sections: { description: "Mô tả", requirements: "Yêu cầu", preferred: "Ưu tiên", benefits: "Phúc lợi" },
    warnings: [],
    ...over,
  };
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const auth = (tokens: (string | null)[] = ["t1"], refreshed: string | null = "t2") => {
  let refreshes = 0;
  return {
    auth: { token: async () => tokens[0] ?? null, refresh: async () => (refreshes++, refreshed) },
    get refreshes() {
      return refreshes;
    },
  };
};

// ---- Lỗi HTTP ----

test("jdParseErrorFromHttp: 403 báo chỉ nhà tuyển dụng, không thử lại", () => {
  const e = jdParseErrorFromHttp(403, { error: "forbidden" });
  assert.equal(e.title, "Chỉ nhà tuyển dụng được dùng");
  assert.equal(e.retry, false);
});

test("jdParseErrorFromHttp: 422 lấy message_vi của API", () => {
  const e = jdParseErrorFromHttp(422, { error: "jd_too_short", message_vi: "JD quá ngắn" });
  assert.equal(e.code, "jd_invalid");
  assert.equal(e.message, "JD quá ngắn");
});

test("jdParseErrorFromHttp: 503 cho thử lại, 413 là file quá lớn, 500 là lỗi chung", () => {
  assert.equal(jdParseErrorFromHttp(503, null).retry, true);
  assert.equal(jdParseErrorFromHttp(503, null).code, "engine_warming");
  assert.equal(jdParseErrorFromHttp(413, null).code, "file_too_large");
  assert.equal(jdParseErrorFromHttp(401, null).code, "unauthorized");
  assert.equal(jdParseErrorFromHttp(429, null).code, "rate_limited");
  assert.equal(jdParseErrorFromHttp(500, null).title, "Chưa phân tích được JD");
});

// ---- parseJd ----

test("parseJd: dán văn bản gửi JSON {jd_text} kèm Bearer", async () => {
  let seen: { url: string; init: RequestInit } | null = null;
  const fetchImpl = (async (url: string, init: RequestInit) => {
    seen = { url, init };
    return json(200, sample());
  }) as typeof fetch;
  const out = await parseJd({ kind: "text", text: "JD dài" }, { auth: auth().auth, apiUrl: API, fetchImpl });
  assert.ok(out.ok);
  assert.ok(seen);
  const s = seen as { url: string; init: RequestInit };
  assert.equal(s.url, `${API}/jd/parse`);
  const h = s.init.headers as Record<string, string>;
  assert.equal(h.Authorization, "Bearer t1");
  assert.equal(h["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(s.init.body as string), { jd_text: "JD dài" });
});

test("parseJd: tải file gửi multipart, không tự đặt Content-Type", async () => {
  let body: unknown = null;
  let headers: Record<string, string> = {};
  const fetchImpl = (async (_u: string, init: RequestInit) => {
    body = init.body;
    headers = init.headers as Record<string, string>;
    return json(200, sample({ source: "file", filename: "jd.pdf" }));
  }) as typeof fetch;
  const file = new File(["%PDF"], "jd.pdf", { type: "application/pdf" });
  const out = await parseJd({ kind: "file", file }, { auth: auth().auth, apiUrl: API, fetchImpl });
  assert.ok(out.ok);
  assert.ok(body instanceof FormData);
  assert.equal(((body as FormData).get("file") as File).name, "jd.pdf");
  assert.equal(headers["Content-Type"], undefined);
});

test("parseJd: 401 thì làm mới phiên và gửi lại một lần", async () => {
  const tokens: string[] = [];
  const fetchImpl = (async (_u: string, init: RequestInit) => {
    tokens.push((init.headers as Record<string, string>).Authorization);
    return tokens.length === 1 ? json(401, {}) : json(200, sample());
  }) as typeof fetch;
  const a = auth();
  const out = await parseJd({ kind: "text", text: "x" }, { auth: a.auth, apiUrl: API, fetchImpl });
  assert.ok(out.ok);
  assert.deepEqual(tokens, ["Bearer t1", "Bearer t2"]);
  assert.equal(a.refreshes, 1);
});

test("parseJd: làm mới phiên thất bại thì báo unauthorized", async () => {
  const fetchImpl = (async () => json(401, {})) as typeof fetch;
  const out = await parseJd({ kind: "text", text: "x" }, { auth: auth(["t1"], null).auth, apiUrl: API, fetchImpl });
  assert.ok(!out.ok);
  assert.equal(out.error.code, "unauthorized");
});

test("parseJd: không có token thì không gọi API", async () => {
  let called = false;
  const fetchImpl = (async () => ((called = true), json(200, sample()))) as typeof fetch;
  const out = await parseJd({ kind: "text", text: "x" }, { auth: auth([null]).auth, apiUrl: API, fetchImpl });
  assert.ok(!out.ok);
  assert.equal(called, false);
});

test("parseJd: thiếu URL API báo chưa cấu hình", async () => {
  const out = await parseJd({ kind: "text", text: "x" }, { auth: auth().auth, apiUrl: "", fetchImpl: (async () => json(200, {})) as typeof fetch });
  assert.ok(!out.ok);
  assert.equal(out.error.code, "matcher_not_configured");
});

test("parseJd: lỗi HTTP dùng bảng lỗi riêng", async () => {
  const fetchImpl = (async () => json(422, { message_vi: "JD dưới 200 ký tự" })) as typeof fetch;
  const out = await parseJd({ kind: "text", text: "x" }, { auth: auth().auth, apiUrl: API, fetchImpl });
  assert.ok(!out.ok);
  assert.equal(out.error.message, "JD dưới 200 ký tự");
});

test("parseJd: body sai dạng thành lỗi chung", async () => {
  const fetchImpl = (async () => json(200, { hello: 1 })) as typeof fetch;
  const out = await parseJd({ kind: "text", text: "x" }, { auth: auth().auth, apiUrl: API, fetchImpl });
  assert.ok(!out.ok);
  assert.equal(out.error.title, "Chưa phân tích được JD");
});

test("parseJd: điền mặc định khi API cũ thiếu trường", async () => {
  const fetchImpl = (async () => json(200, { source: "text", skills: [{ skill_id: "go", name: "Go", level: "required", confidence: 1, extractor: "dict", evidence: null }] })) as typeof fetch;
  const out = await parseJd({ kind: "text", text: "x" }, { auth: auth().auth, apiUrl: API, fetchImpl });
  assert.ok(out.ok);
  assert.deepEqual(out.data.mentioned, []);
  assert.deepEqual(out.data.warnings, []);
  assert.equal(out.data.sections.benefits, "");
  assert.equal(out.data.title, null);
});

test("parseJd: mất mạng báo network", async () => {
  const fetchImpl = (async () => {
    throw new TypeError("Failed to fetch");
  }) as typeof fetch;
  const out = await parseJd({ kind: "text", text: "x" }, { auth: auth().auth, apiUrl: API, fetchImpl });
  assert.ok(!out.ok);
  assert.equal(out.error.code, "network");
});

test("parseJd: quá thời gian báo timeout", async () => {
  const fetchImpl = ((_u: string, init: RequestInit) =>
    new Promise((_r, reject) => init.signal?.addEventListener("abort", () => reject(new Error("aborted"))))) as typeof fetch;
  const out = await parseJd({ kind: "text", text: "x" }, { auth: auth().auth, apiUrl: API, fetchImpl, timeoutMs: 20 });
  assert.ok(!out.ok);
  assert.equal(out.error.code, "timeout");
  assert.equal(out.error.retry, true);
});

test("parseJd: trang tự hủy thì ném lỗi ra ngoài", async () => {
  const ctrl = new AbortController();
  const fetchImpl = ((_u: string, init: RequestInit) =>
    new Promise((_r, reject) => init.signal?.addEventListener("abort", () => reject(new Error("aborted"))))) as typeof fetch;
  const p = parseJd({ kind: "text", text: "x" }, { auth: auth().auth, apiUrl: API, fetchImpl, signal: ctrl.signal });
  setTimeout(() => ctrl.abort(), 5);
  await assert.rejects(p);
});

// ---- Form ----

test("formFromParse: điền form trống, bỏ kỹ năng trùng slug", () => {
  const f = formFromParse(sample());
  assert.equal(f.title, "Backend Java");
  assert.equal(f.requirements, "Yêu cầu");
  assert.equal(f.years_exp_min, "3");
  assert.equal(f.seniority, "middle");
  assert.equal(f.work_mode, "hybrid");
  assert.equal(f.job_family_id, "2");
  assert.deepEqual(f.skills.map((s) => s.slug), ["java", "docker"]);
  assert.equal(f.skills[0].evidence, "3 năm Java");
  assert.equal(f.skills[0].level, "required");
});

test("formFromParse: giữ ô HR đã gõ, thay toàn bộ kỹ năng", () => {
  const prev = { ...EMPTY_FORM, title: "Tiêu đề của HR", seniority: "senior", skills: [{ slug: "php", name: "PHP", level: "required" as const, confidence: null, evidence: null }] };
  const f = formFromParse(sample(), prev);
  assert.equal(f.title, "Tiêu đề của HR");
  assert.equal(f.seniority, "senior");
  assert.equal(f.description, "Mô tả");
  assert.ok(!f.skills.some((s) => s.slug === "php"));
});

test("formFromParse: cấp bậc lạ thì để trống", () => {
  const f = formFromParse(sample({ seniority: "unknown", years_exp_min: null, job_family: null, work_mode: null }));
  assert.equal(f.seniority, "");
  assert.equal(f.years_exp_min, "");
  assert.equal(f.job_family_id, "");
  assert.equal(f.work_mode, "");
});

const base: FormSkill[] = [
  { slug: "java", name: "Java", level: "required", confidence: 0.9, evidence: null },
  { slug: "docker", name: "Docker", level: "preferred", confidence: 0.5, evidence: null },
];

test("isLowConfidence: dưới 0.6 là mờ, null (HR thêm) không mờ; isAiSuggested nhận extractor llm", () => {
  assert.equal(isLowConfidence(base[0]), false);
  assert.equal(isLowConfidence(base[1]), true);
  assert.equal(isLowConfidence({ confidence: null }), false);
  assert.equal(isAiSuggested({ extractor: "llm" }), true);
  assert.equal(isAiSuggested({ extractor: "dict" }), false);
  assert.equal(isAiSuggested({ extractor: null }), false);
  const parsed = formFromParse(sample());
  assert.equal(isAiSuggested(parsed.skills[0]), false);
  assert.equal(isAiSuggested(parsed.skills[1]), true);
});

test("addSkill: thêm mới, đã có thì chỉ đổi cấp độ, slug rỗng bỏ qua", () => {
  const a = addSkill(base, { slug: "kafka", name: "Kafka" }, "preferred");
  assert.equal(a.length, 3);
  assert.equal(a[2].confidence, null);
  const b = addSkill(base, { slug: "docker", name: "Docker" }, "required");
  assert.equal(b.length, 2);
  assert.equal(b[1].level, "required");
  assert.equal(addSkill(base, { slug: "  ", name: "x" }, "required"), base);
});

test("removeSkill, setSkillLevel, toggleSkillLevel", () => {
  assert.deepEqual(removeSkill(base, "java").map((s) => s.slug), ["docker"]);
  assert.equal(setSkillLevel(base, "java", "preferred")[0].level, "preferred");
  const t = toggleSkillLevel(base, "docker");
  assert.equal(t[1].level, "required");
  assert.equal(t[0].level, "required");
});

test("suggestions: bỏ kỹ năng đã có và trùng lặp", () => {
  const s = suggestions(
    [
      { skill_id: "java", name: "Java" },
      { skill_id: "kafka", name: "Kafka" },
      { skill_id: "kafka", name: "Kafka" },
    ],
    base,
  );
  assert.deepEqual(s, [{ skill_id: "kafka", name: "Kafka" }]);
});

test("toSkillsPayload: chỉ slug và level, bỏ trùng", () => {
  assert.deepEqual(toSkillsPayload([...base, base[0]]), [
    { slug: "java", level: "required" },
    { slug: "docker", level: "preferred" },
  ]);
});

test("slugify: bỏ dấu, chữ thường, khoảng trắng thành _", () => {
  assert.equal(slugify("Spring Boot"), "spring_boot");
  assert.equal(slugify("  Đồ họa 3D "), "do_hoa_3d");
  assert.equal(slugify("C#"), "c#");
  assert.equal(slugify("Node.js"), "node.js");
  assert.equal(slugify("C++ / Qt"), "c++_qt");
});

test("splitHighlight: cắt đúng đoạn highlight hợp lệ, trả null nếu ngoài biên", () => {
  assert.deepEqual(splitHighlight("3 năm Java backend", [6, 10]), ["3 năm ", "Java", " backend"]);
  assert.equal(splitHighlight("abc", null), null);
  assert.equal(splitHighlight("abc", [-1, 2]), null);
  assert.equal(splitHighlight("abc", [2, 2]), null);
  assert.equal(splitHighlight("abc", [0, 99]), null);
});

test("formFromJob: chuyển dữ liệu api.hr_get_job sang state form, đổi unknown thành rỗng", () => {
  const job: HrJobDetail = {
    id: 42,
    public_id: "00000000-0000-0000-0000-000000000042",
    title: "Senior Backend",
    description: "Mô tả",
    requirements: null,
    preferred: "Ưu tiên",
    benefits: null,
    years_exp_min: "3.5",
    seniority: "unknown",
    work_mode: "hybrid",
    job_family_id: 1,
    status: "open",
    is_draft: false,
    ui_status: "open",
    skills: [
      { slug: "java", name: "Java", level: "required" },
      { slug: "redis", name: "Redis", level: "preferred" },
    ],
  };
  const f = formFromJob(job);
  assert.equal(f.title, "Senior Backend");
  assert.equal(f.requirements, "");
  assert.equal(f.years_exp_min, "3.5");
  assert.equal(f.seniority, "");
  assert.equal(f.work_mode, "hybrid");
  assert.equal(f.job_family_id, "1");
  assert.deepEqual(
    f.skills.map((s) => [s.slug, s.level, s.confidence]),
    [
      ["java", "required", null],
      ["redis", "preferred", null],
    ],
  );
});

test("parseJobId: chỉ nhận số nguyên dương", () => {
  assert.equal(parseJobId("15"), 15);
  assert.equal(parseJobId("0"), null);
  assert.equal(parseJobId("-1"), null);
  assert.equal(parseJobId("12a"), null);
  assert.equal(parseJobId("moi"), null);
});

test("validateJdForm: kiểm tra tiêu đề, số năm kinh nghiệm (cả dấu phẩy), dựng payload RPC", () => {
  const emptyTitle = validateJdForm(EMPTY_FORM, "draft", null);
  assert.equal(emptyTitle.ok, false);
  if (!emptyTitle.ok) assert.equal(emptyTitle.field, "title");

  const badYears = validateJdForm({ ...EMPTY_FORM, title: "Dev", years_exp_min: "60" }, "publish", null);
  assert.equal(badYears.ok, false);
  if (!badYears.ok) assert.equal(badYears.field, "years_exp_min");

  const valid = validateJdForm(
    {
      ...EMPTY_FORM,
      title: "  Backend Java  ",
      description: "  Mô tả  ",
      years_exp_min: "1,5",
      seniority: "junior",
      work_mode: "hybrid",
      job_family_id: "1",
      skills: base,
    },
    "publish",
    7,
  );
  assert.equal(valid.ok, true);
  if (valid.ok) {
    assert.deepEqual(valid.args, {
      p_job_id: 7,
      p_title: "Backend Java",
      p_description: "Mô tả",
      p_requirements: null,
      p_preferred: null,
      p_benefits: null,
      p_years_exp_min: 1.5,
      p_seniority: "junior",
      p_work_mode: "hybrid",
      p_job_family_id: 1,
      p_action: "publish",
      p_skills: [
        { slug: "java", level: "required" },
        { slug: "docker", level: "preferred" },
      ],
    });
  }
});

test("hrSaveJobErrorMessage: dịch đúng mã lỗi 42501 / 22023 / P0002 / PGRST202", () => {
  assert.match(hrSaveJobErrorMessage({ code: "42501" }), /không có quyền/i);
  assert.match(hrSaveJobErrorMessage({ code: "22023" }), /chưa hợp lệ/i);
  assert.match(hrSaveJobErrorMessage({ code: "P0002" }), /Không tìm thấy JD/i);
  assert.match(hrSaveJobErrorMessage({ code: "PGRST202" }), /0032/);
  assert.match(hrSaveJobErrorMessage({ code: "500" }), /Chưa lưu được JD/i);
});

test("hasFormChanges: phát hiện thay đổi trường hoặc mức kỹ năng", () => {
  const f1 = { ...EMPTY_FORM, title: "Dev", skills: base };
  const f2 = { ...EMPTY_FORM, title: "Dev", skills: [...base] };
  assert.equal(hasFormChanges(f1, f2), false);
  assert.equal(hasFormChanges(f1, { ...f2, title: "Senior Dev" }), true);
  assert.equal(hasFormChanges(f1, { ...f2, skills: toggleSkillLevel(base, "docker") }), true);
});
