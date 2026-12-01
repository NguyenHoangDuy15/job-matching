// Dữ liệu mẫu đúng contract POST /match/single-jd (docs/api/match-single-jd.md) để dựng báo cáo (S5-H02).
// S5-H04 thay bằng API thật trong lib/match-single-source.ts. Import có đuôi .ts để `node --test` chạy được.
import { SCORE_DISCLAIMER, scoreOf, weightsFor, type Components, type SkillMatched, type SkillMissing } from "./match.ts";
import type { JdInput } from "./match-jd.ts";
import type { SingleMatchResponse, SingleWarning } from "./match-single.ts";
import type { GapExtra } from "./skill-gap.ts";

/** Hồ sơ kỹ năng của CV mẫu: slug → mức bằng chứng. */
const CV_SKILLS: Record<string, { name: string; evidence: SkillMatched["evidence"] }> = {
  java: { name: "Java", evidence: "strong" },
  "spring-boot": { name: "Spring Boot", evidence: "strong" },
  postgresql: { name: "PostgreSQL", evidence: "strong" },
  sql: { name: "SQL", evidence: "strong" },
  docker: { name: "Docker", evidence: "listed" },
  git: { name: "Git", evidence: "listed" },
  redis: { name: "Redis", evidence: "user_added" },
};

/** Câu trích từ CV mẫu (đã che PII) cho phần S5-D02: mục CV + câu. */
const CV_SNIPPETS: Record<string, { section: string; text: string }> = {
  java: { section: "experience", text: "Phát triển API thanh toán bằng Java 17 cho 2 triệu người dùng." },
  "spring-boot": { section: "project", text: "Tách hệ thống cũ thành 3 dịch vụ Spring Boot, giảm thời gian triển khai." },
  postgresql: { section: "experience", text: "Thiết kế lược đồ PostgreSQL và tối ưu truy vấn báo cáo." },
  sql: { section: "experience", text: "Viết SQL tổng hợp doanh thu theo ngày cho phòng kế toán." },
  docker: { section: "skills", text: "Kỹ năng: Java, Spring, Docker, Git" },
  git: { section: "skills", text: "Kỹ năng: Java, Spring, Docker, Git" },
};

/** Tỉ lệ tin Backend đang mở có yêu cầu kỹ năng (giả lập mart.skill_weekly.share). */
const SHARE: Record<string, number> = {
  java: 0.61, "spring-boot": 0.47, postgresql: 0.33, sql: 0.44, docker: 0.52, redis: 0.29,
  kafka: 0.31, kubernetes: 0.24, aws: 0.38, python: 0.27, react: 0.12, git: 0.35,
};

/** Câu đầu tiên trong JD có nhắc kỹ năng (mock); JD chọn tin / file thì dùng câu mẫu. */
function jdSentence(text: string | null, re: RegExp, name: string): string {
  if (text) {
    const hit = text.split(/(?<=[.!?\n])\s+/).find((line) => re.test(line));
    if (hit) return hit.trim().slice(0, 160);
  }
  return `…có kinh nghiệm làm việc với ${name} trong dự án thực tế…`;
}

/** Từ điển nhỏ để mock "trích kỹ năng" từ văn bản dán vào. */
const DICT: { slug: string; name: string; re: RegExp }[] = [
  { slug: "java", name: "Java", re: /\bjava\b(?!\s*script)/i },
  { slug: "spring-boot", name: "Spring Boot", re: /spring\s*boot/i },
  { slug: "postgresql", name: "PostgreSQL", re: /postgre/i },
  { slug: "sql", name: "SQL", re: /\bsql\b/i },
  { slug: "docker", name: "Docker", re: /docker/i },
  { slug: "redis", name: "Redis", re: /redis/i },
  { slug: "kafka", name: "Kafka", re: /kafka/i },
  { slug: "kubernetes", name: "Kubernetes", re: /kubernetes|\bk8s\b/i },
  { slug: "aws", name: "AWS", re: /\baws\b/i },
  { slug: "python", name: "Python", re: /python/i },
  { slug: "react", name: "React", re: /\breact/i },
  { slug: "git", name: "Git", re: /\bgit\b/i },
];

const FEW_SKILLS = 3;

const WARN: Record<string, (x: { n?: number; k?: number }) => string> = {
  no_skills: () =>
    "Không đủ thông tin kỹ năng: JD không nêu kỹ năng nào trong từ điển, điểm tính trên các thành phần còn lại.",
  few_skills: ({ n }) => `JD chỉ nêu ${n} kỹ năng, điểm Kỹ năng kém tin cậy.`,
  short_jd: () => "JD ngắn, nên dán đủ phần Yêu cầu.",
  components_dropped: ({ k }) => `Điểm chỉ dựa trên ${k}/4 thành phần, trọng số đã chia lại (tổng vẫn bằng 1).`,
  cv_not_confirmed: () => "CV chưa xác nhận hồ sơ: xác nhận để điểm sát hơn.",
};

function warn(code: string, x: { n?: number; k?: number } = {}, extra: Partial<SingleWarning> = {}): SingleWarning {
  return { code, message_vi: WARN[code](x), ...extra };
}

/** Chia kỹ năng JD thành khớp / còn thiếu theo hồ sơ CV mẫu; nửa đầu là bắt buộc, còn lại ưu tiên. */
function matchSkills(jdSkills: { slug: string; name: string }[]) {
  const matched: SkillMatched[] = [];
  const missing: SkillMissing[] = [];
  const cut = Math.ceil(jdSkills.length / 2);
  jdSkills.forEach((s, i) => {
    const level = i < cut ? "required" : "preferred";
    const cv = CV_SKILLS[s.slug];
    if (cv) matched.push({ skill_id: s.slug, skill: s.name, level, via: null, relation: "exact", evidence: cv.evidence });
    else missing.push({ skill_id: s.slug, skill: s.name, level });
  });
  return { matched, missing };
}

export function mockSingleMatch(
  cvId: string,
  input: JdInput,
  opts: { cvConfirmed: boolean; now?: Date } = { cvConfirmed: true },
): SingleMatchResponse {
  const now = opts.now ?? new Date();
  let jdSkills: { slug: string; name: string }[];
  let components: Components;
  const warnings: SingleWarning[] = [];

  if (input.kind === "job") {
    jdSkills = DICT.filter((d) => ["java", "spring-boot", "postgresql", "docker", "kafka", "redis"].includes(d.slug));
    components = { K: 0.9, M: 0.8, E: 0.85, X: 1 };
  } else if (input.kind === "text") {
    jdSkills = DICT.filter((d) => d.re.test(input.text));
    components = jdSkills.length ? { K: 0.82, M: 0.71, E: 0.88, X: null } : { K: 0.62, M: null, E: 0.7, X: null };
    if (jdSkills.length === 0) warnings.push(warn("no_skills"));
    else if (jdSkills.length <= FEW_SKILLS) warnings.push(warn("few_skills", { n: jdSkills.length }));
    if (input.text.length < 600) warnings.push(warn("short_jd"));
  } else {
    jdSkills = DICT.filter((d) => ["java", "sql", "aws", "kafka"].includes(d.slug));
    components = { K: 0.74, M: 0.6, E: 0.79, X: 0.5 };
  }

  const missingComps = (Object.keys(components) as (keyof Components)[]).filter((k) => components[k] == null);
  if (missingComps.length) warnings.push(warn("components_dropped", { k: 4 - missingComps.length }, { missing: missingComps }));
  if (!opts.cvConfirmed) warnings.push(warn("cv_not_confirmed"));

  const base = matchSkills(jdSkills);
  const jdText = input.kind === "text" ? input.text : null;
  const extra = (slug: string, name: string): GapExtra => {
    const d = DICT.find((x) => x.slug === slug);
    const cv = CV_SNIPPETS[slug];
    return {
      jd_snippet: jdSentence(jdText, d?.re ?? new RegExp(name, "i"), name),
      cv_snippet: cv?.text ?? null,
      cv_section: cv?.section ?? null,
      market_share: SHARE[slug] ?? null,
      market_family: "Backend",
    };
  };
  const matched = base.matched.map((m) => ({ ...m, ...extra(m.skill_id, m.skill) }));
  const missing = base.missing.map((m) => ({ ...m, ...extra(m.skill_id, m.skill), cv_snippet: null, cv_section: null }));
  const isJob = input.kind === "job";
  const valid = new Date(now.getTime() + 15 * 86_400_000).toISOString().slice(0, 10);

  return {
    request_id: null,
    cv_id: cvId,
    source: input.kind,
    job: {
      public_id: isJob ? input.publicId : null,
      origin: isJob ? "crawled" : "user_paste",
      title: isJob ? input.title : input.kind === "file" ? input.file.name.replace(/\.(pdf|docx)$/i, "") : "",
      company: isJob ? "Công ty mẫu" : null,
      provinces: isJob ? ["Hà Nội"] : [],
      work_mode: isJob ? "hybrid" : "unknown",
      seniority: "middle",
      years_exp_min: components.X == null ? null : 2,
      valid_through: isJob ? valid : null,
      apply_url: isJob ? "https://example.com/tin-mau" : null,
      in_corpus: isJob,
    },
    score: scoreOf(components),
    components,
    weights_used: weightsFor(components),
    explanation: [
      matched.length || missing.length ? `Khớp ${matched.length}/${matched.length + missing.length} kỹ năng JD nêu` : "JD không nêu kỹ năng",
      components.X == null ? "JD không ghi số năm kinh nghiệm" : components.X >= 1 ? "đủ kinh nghiệm" : "chưa đủ kinh nghiệm",
      components.E != null ? `nội dung CV gần với JD này hơn ${Math.round(components.E * 100)}% tin đang mở` : null,
    ]
      .filter(Boolean)
      .join(" · "),
    skills_matched: matched,
    skills_missing: missing,
    gap: {
      missing: [...missing].sort((a, b) => (a.level === b.level ? 0 : a.level === "required" ? -1 : 1)),
      weak: matched.filter((m) => m.evidence !== "strong" || m.relation !== "exact"),
      strong: matched.filter((m) => m.evidence === "strong" && m.relation === "exact"),
    },
    warnings,
    engine_version: "mock",
    corpus_size: 1624,
    latency_ms: 640,
    scored_at: now.toISOString(),
    note: SCORE_DISCLAIMER,
  };
}
