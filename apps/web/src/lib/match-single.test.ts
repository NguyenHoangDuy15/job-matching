// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { scoreOf } from "./match.ts";
import {
  canActOnJob,
  componentSentence,
  droppedComponents,
  reportTitle,
  scoredAtText,
  splitWarnings,
  type SingleJob,
} from "./match-single.ts";
import { mockSingleMatch } from "./match-single-mock.ts";

const CV = "2f0c1d2e-3a4b-4c5d-8e9f-0a1b2c3d4e5f";
const JOB = "6b1e2f0c-1d2e-4a4b-8c5d-0a1b2c3d4e5f";
const JD_TEXT = (body: string) => `Mô tả công việc\n${body}\n${"Chi tiết công việc và quyền lợi. ".repeat(20)}`;

const baseJob: SingleJob = {
  public_id: JOB,
  origin: "crawled",
  title: "Backend Developer (Java)",
  company: "Công ty C",
  provinces: ["Hà Nội"],
  work_mode: "hybrid",
  seniority: "middle",
  years_exp_min: 2,
  valid_through: "2026-12-12",
  apply_url: "https://example.com",
  in_corpus: true,
};

test("câu giải thích từng thành phần: K, E theo phân vị; M đếm kỹ năng; X theo số năm", () => {
  const r = {
    components: { K: 0.82, M: 0.71, E: 0.88, X: null },
    job: { ...baseJob, years_exp_min: null },
    skills_matched: [
      { skill_id: "java", skill: "Java", level: "required" as const, via: null, relation: "exact" as const, evidence: "strong" as const },
      { skill_id: "docker", skill: "Docker", level: "required" as const, via: null, relation: "exact" as const, evidence: "listed" as const },
      { skill_id: "redis", skill: "Redis", level: "preferred" as const, via: null, relation: "exact" as const, evidence: "user_added" as const },
    ],
    skills_missing: [
      { skill_id: "kafka", skill: "Kafka", level: "required" as const },
      { skill_id: "aws", skill: "AWS", level: "preferred" as const },
    ],
  };
  assert.equal(componentSentence("K", r), "Từ khóa trong CV khớp JD này hơn 82% tin đang mở");
  assert.equal(componentSentence("E", r), "Nội dung CV gần với JD này hơn 88% tin đang mở");
  assert.equal(componentSentence("M", r), "Khớp 2/3 kỹ năng bắt buộc (thiếu Kafka) · 1/2 ưu tiên · 1 có bằng chứng, 2 chưa thể hiện rõ");
  assert.equal(componentSentence("X", r), "JD không ghi số năm kinh nghiệm");

  assert.equal(componentSentence("X", { ...r, components: { ...r.components, X: 1 }, job: baseJob }), "Đủ số năm kinh nghiệm JD yêu cầu (≥ 2 năm)");
  assert.equal(componentSentence("X", { ...r, components: { ...r.components, X: 0.5 }, job: baseJob }), "Chưa đủ số năm kinh nghiệm JD yêu cầu (≥ 2 năm)");
  assert.match(componentSentence("M", { ...r, components: { ...r.components, M: null } }), /không nêu kỹ năng nào/);
});

test("cảnh báo: tách nhắc xác nhận hồ sơ khỏi cảnh báo về điểm; thành phần bị bỏ", () => {
  const { score, profile } = splitWarnings([
    { code: "components_dropped", message_vi: "Điểm chỉ dựa trên 3/4 thành phần…" },
    { code: "cv_not_confirmed", message_vi: "CV chưa xác nhận hồ sơ…" },
  ]);
  assert.deepEqual(score.map((w) => w.code), ["components_dropped"]);
  assert.equal(profile?.code, "cv_not_confirmed");
  assert.deepEqual(droppedComponents({ K: 0.5, M: null, E: 0.7, X: null }), ["M", "X"]);
});

test("nút Lưu / Xem tin / Ứng tuyển chỉ với tin đang mở trên JobMatch; tiêu đề theo nguồn", () => {
  assert.equal(canActOnJob(baseJob), true);
  assert.equal(canActOnJob({ ...baseJob, in_corpus: false }), false); // tin đã đóng
  assert.equal(canActOnJob({ ...baseJob, origin: "user_paste", public_id: null }), false);

  assert.equal(reportTitle({ source: "job", job: baseJob }), "Backend Developer (Java)");
  assert.equal(reportTitle({ source: "text", job: { ...baseJob, title: "" } }), "JD bạn dán");
  assert.equal(reportTitle({ source: "file", job: { ...baseJob, title: "" } }), "File JD bạn tải lên");
  assert.equal(scoredAtText("2026-11-30T15:02:11+07:00"), "15:02 30/11");
});

test("dữ liệu mẫu theo contract: tin, JD không có kỹ năng, JD ít kỹ năng, CV chưa xác nhận", () => {
  const job = mockSingleMatch(CV, { kind: "job", publicId: JOB, title: "Backend" });
  assert.equal(job.source, "job");
  assert.equal(job.job.in_corpus, true);
  assert.equal(job.score, scoreOf(job.components));
  assert.equal(job.score, 87.8); // ranker-v1.2: 100 × (0,25·0,9 + 0,65·0,85 + 0,1·1)
  assert.deepEqual(job.warnings, []);
  assert.deepEqual(job.gap.missing.map((s) => s.skill), ["Kafka"]);

  const none = mockSingleMatch(CV, { kind: "text", text: JD_TEXT("Tuyển nhân viên kinh doanh, giao tiếp tốt.") });
  assert.equal(none.components.M, null);
  assert.equal(none.job.origin, "user_paste");
  assert.deepEqual(none.warnings.map((w) => w.code), ["no_skills", "components_dropped"]);
  assert.match(none.warnings[1].message_vi, /2\/4 thành phần/);

  const few = mockSingleMatch(CV, { kind: "text", text: JD_TEXT("Yêu cầu Java, Kafka.") }, { cvConfirmed: false });
  assert.deepEqual(few.warnings.map((w) => w.code), ["few_skills", "components_dropped", "cv_not_confirmed"]);
  assert.equal(few.score, scoreOf(few.components));
  assert.equal(few.score, 86.3); // ranker-v1.2 (v1.1: 79,7)
});
