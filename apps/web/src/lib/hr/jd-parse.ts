// HR tạo / sửa JD (S5-T05, US-23): gọi POST /jd/parse (docs/api/jd-parse.md) để trích kỹ năng,
// rồi đổi kết quả thành trạng thái form cho HR chỉnh bắt buộc / ưu tiên trước khi lưu (api.hr_save_job).
// Cách gọi giống lib/match-single-source.ts: JWT người dùng, 401 thì làm mới phiên và gửi lại một lần.
import { matchError, type MatchError } from "../match-errors.ts";
import { MATCH_API_URL, type MatchAuth } from "../match-source.ts";

export type SkillLevel = "required" | "preferred";

export type ParsedSkill = {
  /** Slug trong ref.skills (vd. "spring_boot"), dùng thẳng khi lưu. */
  skill_id: string;
  name: string;
  level: SkillLevel;
  confidence: number;
  extractor: string;
  evidence: { text: string; highlight: [number, number] } | null;
};

export type JdParseWarning = { code: string; message_vi: string };

export type JdParseLlm = {
  status: "not_needed" | "called" | "cache" | "unavailable" | "over_budget" | "off";
  model?: string;
  added?: number;
};

export type JdParseResponse = {
  source: "text" | "file";
  filename: string | null;
  title: string | null;
  skills: ParsedSkill[];
  counts?: Record<string, number>;
  mentioned: { skill_id: string; name: string }[];
  years_exp_min: number | null;
  years_exp_max: number | null;
  seniority: string | null;
  job_family: { id: number; name: string; method?: string } | null;
  work_mode: string | null;
  sections: { description: string; requirements: string; preferred: string; benefits: string };
  warnings: JdParseWarning[];
  llm?: JdParseLlm | null;
  parser_version?: string;
};

export type JdParseInput = { kind: "text"; text: string } | { kind: "file"; file: File };

export type JdParseOutcome = { ok: true; data: JdParseResponse } | { ok: false; error: MatchError };

/** Đọc file, tách section, trích kỹ năng (có thể gọi AI) cộng thời gian Render thức dậy. */
export const JD_PARSE_TIMEOUT_MS = 45_000;
/** Kỹ năng có độ tin cậy dưới ngưỡng này hiện mờ để HR xem lại (docs/api/jd-parse.md). */
export const LOW_CONFIDENCE = 0.6;

export type ParseJdOptions = {
  auth: MatchAuth;
  apiUrl?: string;
  signal?: AbortSignal;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
};

/** Lỗi của POST /jd/parse. 400/422 lấy câu tiếng Việt API gửi trong message_vi. */
export function jdParseErrorFromHttp(status: number, body: unknown): MatchError {
  const b = body && typeof body === "object" ? (body as { message_vi?: unknown }) : {};
  const vi = typeof b.message_vi === "string" && b.message_vi.trim() ? b.message_vi : null;
  if (status === 401) return matchError("unauthorized");
  if (status === 403) {
    return {
      code: "unauthorized",
      title: "Chỉ nhà tuyển dụng được dùng",
      message: "Tài khoản này chưa được duyệt là nhà tuyển dụng nên chưa phân tích được JD.",
      retry: false,
    };
  }
  if (status === 413) return matchError("file_too_large");
  if (status === 400 || status === 422) {
    const base = matchError("jd_invalid");
    return vi ? { ...base, message: vi } : base;
  }
  if (status === 429) return { ...matchError("rate_limited"), message: "Bạn phân tích JD quá nhanh. Hãy thử lại sau 1 phút." };
  if (status === 503) {
    return {
      code: "engine_warming",
      title: "Máy chủ đang khởi động",
      message: vi ?? "Máy chủ phân tích JD vừa bật lại. Hãy thử lại sau ít giây.",
      retry: true,
    };
  }
  return { ...matchError("unknown"), title: "Chưa phân tích được JD" };
}

function errTimeout(): MatchError {
  return { ...matchError("timeout"), title: "Phân tích JD lâu hơn bình thường", message: "Sau 45 giây vẫn chưa có kết quả, có thể máy chủ đang khởi động. Hãy thử lại." };
}

export async function parseJd(input: JdParseInput, opts: ParseJdOptions): Promise<JdParseOutcome> {
  const { auth, signal } = opts;
  const apiUrl = opts.apiUrl ?? MATCH_API_URL;
  const doFetch = opts.fetchImpl ?? fetch;
  if (!apiUrl) return { ok: false, error: { ...matchError("matcher_not_configured"), message: "Chưa cấu hình địa chỉ API phân tích JD (NEXT_PUBLIC_CV_API_URL)." } };

  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, opts.timeoutMs ?? JD_PARSE_TIMEOUT_MS);
  const onAbort = () => ctrl.abort(signal?.reason);
  signal?.addEventListener("abort", onAbort);
  if (signal?.aborted) onAbort();

  const post = (token: string) => {
    if (ctrl.signal.aborted) return Promise.reject(ctrl.signal.reason ?? new Error("aborted"));
    const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
    let body: string | FormData;
    if (input.kind === "text") {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify({ jd_text: input.text });
    } else {
      // Dựng FormData mỗi lần gửi; để trình duyệt tự đặt boundary.
      const form = new FormData();
      form.set("file", input.file, input.file.name);
      body = form;
    }
    return doFetch(`${apiUrl}/jd/parse`, { method: "POST", headers, body, signal: ctrl.signal });
  };

  try {
    let token = await auth.token();
    if (!token) return { ok: false, error: matchError("unauthorized") };
    let res = await post(token);
    if (res.status === 401) {
      token = await auth.refresh();
      if (!token) return { ok: false, error: matchError("unauthorized") };
      res = await post(token);
    }
    const body: unknown = await res.json().catch(() => null);
    if (!res.ok) return { ok: false, error: jdParseErrorFromHttp(res.status, body) };
    if (!isParseResponse(body)) return { ok: false, error: jdParseErrorFromHttp(500, null) };
    return { ok: true, data: normalize(body) };
  } catch (err) {
    if (signal?.aborted) throw err;
    return { ok: false, error: timedOut ? errTimeout() : matchError("network") };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }
}

function isParseResponse(body: unknown): body is JdParseResponse {
  if (!body || typeof body !== "object") return false;
  return Array.isArray((body as { skills?: unknown }).skills);
}

function normalize(b: JdParseResponse): JdParseResponse {
  const s = b.sections ?? ({} as Partial<JdParseResponse["sections"]>);
  return {
    ...b,
    title: b.title ?? null,
    skills: b.skills.filter((x) => x && typeof x.skill_id === "string"),
    mentioned: b.mentioned ?? [],
    warnings: b.warnings ?? [],
    years_exp_min: b.years_exp_min ?? null,
    years_exp_max: b.years_exp_max ?? null,
    seniority: b.seniority ?? null,
    job_family: b.job_family ?? null,
    work_mode: b.work_mode ?? null,
    sections: {
      description: s.description ?? "",
      requirements: s.requirements ?? "",
      preferred: s.preferred ?? "",
      benefits: s.benefits ?? "",
    },
  };
}

// ---- Trạng thái form ----

export type FormSkill = {
  slug: string;
  name: string;
  level: SkillLevel;
  /** null: HR tự thêm hoặc đọc từ JD đã lưu. */
  confidence: number | null;
  /** "dict" | "jev" | "llm" từ /jd/parse; null nếu HR tự thêm hoặc đọc từ DB. */
  extractor?: string | null;
  evidence: string | null;
  /** [đầu, cuối) trong evidence để tô vàng; null/undefined nếu không có. */
  evidenceHighlight?: [number, number] | null;
};

export type JdFormValues = {
  title: string;
  description: string;
  requirements: string;
  preferred: string;
  benefits: string;
  /** Chuỗi để gắn vào ô nhập; "" = không yêu cầu / không rõ. */
  years_exp_min: string;
  seniority: string;
  work_mode: string;
  job_family_id: string;
  skills: FormSkill[];
};

export const EMPTY_FORM: JdFormValues = {
  title: "",
  description: "",
  requirements: "",
  preferred: "",
  benefits: "",
  years_exp_min: "",
  seniority: "",
  work_mode: "",
  job_family_id: "",
  skills: [],
};

export const SENIORITIES = ["intern", "fresher", "junior", "middle", "senior", "lead", "manager"] as const;
export const SENIORITY_LABEL: Record<string, string> = {
  intern: "Thực tập",
  fresher: "Fresher",
  junior: "Junior",
  middle: "Middle",
  senior: "Senior",
  lead: "Lead",
  manager: "Quản lý",
};

export const HR_WORK_MODES = ["onsite", "hybrid", "remote"] as const;
export const HR_WORK_MODE_LABEL: Record<string, string> = {
  onsite: "Tại văn phòng",
  hybrid: "Hybrid",
  remote: "Remote",
};

/** 8 nhóm nghề IT khớp ref.job_families (db/seed/seed_reference_data.sql). */
export const JOB_FAMILIES: readonly { id: number; name: string }[] = [
  { id: 1, name: "Backend" },
  { id: 2, name: "Frontend" },
  { id: 3, name: "Fullstack" },
  { id: 4, name: "Mobile" },
  { id: 5, name: "Data & AI" },
  { id: 6, name: "DevOps & Cloud" },
  { id: 7, name: "QA / Tester" },
  { id: 8, name: "Product / BA / Khác" },
];

export type SaveJobAction = "draft" | "publish" | "close";

/** Dòng trả về từ RPC api.hr_get_job (migration 0032). */
export type HrJobDetail = {
  id: number | string;
  public_id: string;
  title: string;
  description: string | null;
  requirements: string | null;
  preferred: string | null;
  benefits: string | null;
  years_exp_min: number | string | null;
  seniority: string | null;
  work_mode: string | null;
  job_family_id: number | string | null;
  status: string;
  is_draft: boolean;
  ui_status: "draft" | "open" | "closed";
  skills: { slug: string; name: string; level: SkillLevel }[];
};

export const MAX_JOB_TITLE = 300;
export const MAX_JOB_YEARS = 50;

export function isLowConfidence(s: Pick<FormSkill, "confidence">): boolean {
  return s.confidence !== null && s.confidence < LOW_CONFIDENCE;
}

/** Kỹ năng do Tầng 3 AI gợi ý thêm (S5-D04, docs/api/jd-parse.md): hiện nhãn "AI gợi ý" để HR kiểm. */
export function isAiSuggested(s: Pick<FormSkill, "extractor">): boolean {
  return s.extractor === "llm";
}

/** Tách câu trích theo [đầu, cuối) từ /jd/parse để tô vàng tên kỹ năng. */
export function splitHighlight(
  text: string,
  range: [number, number] | null | undefined,
): [string, string, string] | null {
  if (!range || range.length !== 2) return null;
  const [start, end] = range;
  if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end <= start || end > text.length) {
    return null;
  }
  return [text.slice(0, start), text.slice(start, end), text.slice(end)];
}

/** Đổi kết quả /jd/parse thành giá trị form. Ô HR đã gõ (khác rỗng) được giữ, trừ kỹ năng. */
export function formFromParse(data: JdParseResponse, prev: JdFormValues = EMPTY_FORM): JdFormValues {
  const keep = (old: string, next: string | null | undefined) => (old.trim() ? old : (next ?? "").trim());
  const skills: FormSkill[] = [];
  for (const s of data.skills) {
    if (skills.some((x) => x.slug === s.skill_id)) continue;
    skills.push({
      slug: s.skill_id,
      name: s.name,
      level: s.level === "required" ? "required" : "preferred",
      confidence: typeof s.confidence === "number" ? s.confidence : null,
      extractor: typeof s.extractor === "string" ? s.extractor : null,
      evidence: s.evidence?.text ?? null,
      evidenceHighlight: s.evidence?.highlight ?? null,
    });
  }
  return {
    title: keep(prev.title, data.title),
    description: keep(prev.description, data.sections.description),
    requirements: keep(prev.requirements, data.sections.requirements),
    preferred: keep(prev.preferred, data.sections.preferred),
    benefits: keep(prev.benefits, data.sections.benefits),
    years_exp_min: prev.years_exp_min || (data.years_exp_min === null ? "" : String(data.years_exp_min)),
    seniority: prev.seniority || (data.seniority && SENIORITY_LABEL[data.seniority] ? data.seniority : ""),
    work_mode: prev.work_mode || (data.work_mode && HR_WORK_MODE_LABEL[data.work_mode] ? data.work_mode : ""),
    job_family_id:
      prev.job_family_id || (data.job_family && JOB_FAMILIES.some((f) => f.id === data.job_family?.id) ? String(data.job_family.id) : ""),
    skills,
  };
}

/** Đổi kết quả api.hr_get_job thành giá trị khởi tạo cho form sửa JD. */
export function formFromJob(job: HrJobDetail): JdFormValues {
  const years = job.years_exp_min === null || job.years_exp_min === "" ? "" : String(Number(job.years_exp_min));
  const familyNum = job.job_family_id == null ? null : Number(job.job_family_id);
  return {
    title: job.title ?? "",
    description: job.description ?? "",
    requirements: job.requirements ?? "",
    preferred: job.preferred ?? "",
    benefits: job.benefits ?? "",
    years_exp_min: years === "NaN" ? "" : years,
    seniority: job.seniority && SENIORITY_LABEL[job.seniority] ? job.seniority : "",
    work_mode: job.work_mode && HR_WORK_MODE_LABEL[job.work_mode] ? job.work_mode : "",
    job_family_id: familyNum != null && JOB_FAMILIES.some((f) => f.id === familyNum) ? String(familyNum) : "",
    skills: (job.skills ?? []).map((s) => ({
      slug: s.slug,
      name: s.name,
      level: s.level === "required" ? "required" : "preferred",
      confidence: null,
      evidence: null,
      evidenceHighlight: null,
    })),
  };
}

/** Đọc tham số [id] trên URL sửa JD; chỉ nhận số nguyên dương. */
export function parseJobId(raw: string): number | null {
  if (!/^[1-9]\d*$/.test(raw)) return null;
  const n = Number(raw);
  return Number.isSafeInteger(n) ? n : null;
}

export type HrSaveJobArgs = {
  p_job_id: number | null;
  p_title: string;
  p_description: string | null;
  p_requirements: string | null;
  p_preferred: string | null;
  p_benefits: string | null;
  p_years_exp_min: number | null;
  p_seniority: string | null;
  p_work_mode: string | null;
  p_job_family_id: number | null;
  p_action: SaveJobAction;
  p_skills: { slug: string; level: SkillLevel }[];
};

export type ValidateJdResult =
  | { ok: true; args: HrSaveJobArgs }
  | { ok: false; error: string; field?: "title" | "years_exp_min" };

/** Kiểm tra form và dựng tham số cho RPC api.hr_save_job (migration 0032). */
export function validateJdForm(
  values: JdFormValues,
  action: SaveJobAction,
  jobId: number | null,
): ValidateJdResult {
  const title = values.title.trim();
  if (!title) return { ok: false, error: "Vui lòng nhập tiêu đề vị trí.", field: "title" };
  if (title.length > MAX_JOB_TITLE) {
    return { ok: false, error: `Tiêu đề tối đa ${MAX_JOB_TITLE} ký tự.`, field: "title" };
  }

  let yearsMin: number | null = null;
  const yearsRaw = values.years_exp_min.trim().replace(",", ".");
  if (yearsRaw !== "") {
    if (!/^\d+(\.\d+)?$/.test(yearsRaw)) {
      return { ok: false, error: "Số năm kinh nghiệm phải là số không âm, ví dụ 1,5.", field: "years_exp_min" };
    }
    const n = Math.round(Number(yearsRaw) * 10) / 10;
    if (!Number.isFinite(n) || n < 0 || n > MAX_JOB_YEARS) {
      return { ok: false, error: `Số năm kinh nghiệm từ 0 đến ${MAX_JOB_YEARS}.`, field: "years_exp_min" };
    }
    yearsMin = n;
  }

  const seniority = values.seniority && SENIORITY_LABEL[values.seniority] ? values.seniority : null;
  const workMode = values.work_mode && HR_WORK_MODE_LABEL[values.work_mode] ? values.work_mode : null;
  const familyNum = values.job_family_id ? Number(values.job_family_id) : null;
  const jobFamilyId =
    familyNum != null && JOB_FAMILIES.some((f) => f.id === familyNum) ? familyNum : null;

  return {
    ok: true,
    args: {
      p_job_id: jobId,
      p_title: title,
      p_description: values.description.trim() || null,
      p_requirements: values.requirements.trim() || null,
      p_preferred: values.preferred.trim() || null,
      p_benefits: values.benefits.trim() || null,
      p_years_exp_min: yearsMin,
      p_seniority: seniority,
      p_work_mode: workMode,
      p_job_family_id: jobFamilyId,
      p_action: action,
      p_skills: toSkillsPayload(values.skills),
    },
  };
}

/** Dịch mã lỗi của api.hr_save_job / api.hr_get_job (migration 0032) sang tiếng Việt. */
export function hrSaveJobErrorMessage(
  err: { code?: string | null; message?: string | null } | null | undefined,
): string {
  switch (err?.code) {
    case "42501":
      return "Bạn không có quyền lưu JD (tài khoản cần được duyệt là nhà tuyển dụng).";
    case "22023":
      return "Thông tin JD chưa hợp lệ. Hãy kiểm tra lại tiêu đề, số năm kinh nghiệm hoặc kỹ năng.";
    case "P0002":
      return "Không tìm thấy JD này hoặc JD thuộc công ty khác.";
    case "PGRST202":
      return "Database chưa có migration 0032 (api.hr_save_job). Báo nhóm chạy migration rồi thử lại.";
    default:
      return "Chưa lưu được JD, hãy thử lại sau ít phút.";
  }
}

/** Thêm kỹ năng; đã có thì chỉ đổi cấp độ. */
export function addSkill(skills: FormSkill[], skill: { slug: string; name: string }, level: SkillLevel): FormSkill[] {
  const slug = skill.slug.trim();
  if (!slug) return skills;
  if (skills.some((s) => s.slug === slug)) return setSkillLevel(skills, slug, level);
  return [...skills, { slug, name: skill.name.trim() || slug, level, confidence: null, evidence: null }];
}

export function removeSkill(skills: FormSkill[], slug: string): FormSkill[] {
  return skills.filter((s) => s.slug !== slug);
}

export function setSkillLevel(skills: FormSkill[], slug: string, level: SkillLevel): FormSkill[] {
  return skills.map((s) => (s.slug === slug ? { ...s, level } : s));
}

export function toggleSkillLevel(skills: FormSkill[], slug: string): FormSkill[] {
  return skills.map((s) => (s.slug === slug ? { ...s, level: s.level === "required" ? "preferred" : "required" } : s));
}

/** Gợi ý "Thêm?": kỹ năng JD có nhắc nhưng chưa nằm trong danh sách. */
export function suggestions(mentioned: { skill_id: string; name: string }[], skills: FormSkill[]): { skill_id: string; name: string }[] {
  const have = new Set(skills.map((s) => s.slug));
  const seen = new Set<string>();
  return mentioned.filter((m) => !have.has(m.skill_id) && !seen.has(m.skill_id) && (seen.add(m.skill_id), true));
}

/** Body p_skills cho api.hr_save_job. */
export function toSkillsPayload(skills: FormSkill[]): { slug: string; level: SkillLevel }[] {
  const seen = new Set<string>();
  const out: { slug: string; level: SkillLevel }[] = [];
  for (const s of skills) {
    if (seen.has(s.slug)) continue;
    seen.add(s.slug);
    out.push({ slug: s.slug, level: s.level });
  }
  return out;
}

/** Có thay đổi chưa lưu so với giá trị gốc hay không. */
export function hasFormChanges(a: JdFormValues, b: JdFormValues): boolean {
  if (
    a.title !== b.title ||
    a.description !== b.description ||
    a.requirements !== b.requirements ||
    a.preferred !== b.preferred ||
    a.benefits !== b.benefits ||
    a.years_exp_min !== b.years_exp_min ||
    a.seniority !== b.seniority ||
    a.work_mode !== b.work_mode ||
    a.job_family_id !== b.job_family_id ||
    a.skills.length !== b.skills.length
  ) {
    return true;
  }
  return a.skills.some((s, i) => s.slug !== b.skills[i].slug || s.level !== b.skills[i].level);
}

/** Đổi tên kỹ năng tự gõ thành slug giống ref.skills (chữ thường, khoảng trắng → "_"). */
export function slugify(name: string): string {
  return name
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/gi, "d")
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9+#.]+/g, "_")
    .replace(/^_+|_+$/g, "");
}
