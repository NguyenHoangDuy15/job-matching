// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { displayWeights, formulaText } from "./match.ts";
import { fromSaved, historyTag, historyTitle, parseRequestId, type SavedSingleMatch } from "./match-single-saved.ts";

const CV = "2f0c1d2e-3a4b-4c5d-8e9f-0a1b2c3d4e5f";
const JOB = "6b1e2f0c-1d2e-4a4b-8c5d-0a1b2c3d4e5f";

const saved = (job: Partial<SavedSingleMatch["job"]> = {}, extra: Partial<SavedSingleMatch> = {}): SavedSingleMatch => ({
  request_id: 123,
  cv_id: CV,
  created_at: "2026-11-30T08:02:11+00:00",
  engine_version: "ranker-v1.1",
  corpus_size: 1586,
  latency_ms: 640,
  score: 79.7,
  components: { K: 0.82, M: 0.71, E: 0.88, X: null },
  gap: {
    missing: [{ skill_id: "kafka", skill: "Kafka", level: "required" }],
    weak: [{ skill_id: "docker", skill: "Docker", level: "required", via: null, relation: "exact", evidence: "listed" }],
    strong: [{ skill_id: "java", skill: "Java", level: "required", via: null, relation: "exact", evidence: "strong" }],
  },
  explanation: "Khớp 2/3 kỹ năng bắt buộc",
  job: {
    public_id: JOB,
    origin: "crawled",
    title: "Backend Developer (Java)",
    company: "Công ty C",
    status: "open",
    valid_through: "2026-12-12",
    apply_url: "https://example.com",
    jd_text: null,
    ...job,
  },
  ...extra,
});

test("mở lại tin còn mở: dạng báo cáo đầy đủ, kỹ năng lấy từ gap, trọng số dựng lại từ thành phần", () => {
  const r = fromSaved(saved(), { cvConfirmed: true, today: "2026-12-01" });
  assert.equal(r.source, "job");
  assert.equal(r.job.in_corpus, true);
  assert.equal(r.request_id, 123);
  assert.equal(r.scored_at, "2026-11-30T08:02:11+00:00");
  assert.deepEqual(r.skills_missing.map((s) => s.skill), ["Kafka"]);
  assert.deepEqual(r.skills_matched.map((s) => s.skill), ["Docker", "Java"]);
  assert.deepEqual(r.warnings.map((w) => w.code), ["components_dropped"]);
  assert.match(r.warnings[0].message_vi, /3\/4 thành phần/);
  assert.equal(formulaText(displayWeights(r)), "100 × (0,28 × K + 0,39 × M + 0,33 × E)");
});

test("mở lại tin đã đóng / JD dán / CV chưa xác nhận: cảnh báo tính lại, không còn nút Ứng tuyển", () => {
  const closed = fromSaved(saved({ status: "closed" }, { components: { K: 0.9, M: 0.8, E: 0.85, X: 1 } }), {
    cvConfirmed: false,
    today: "2026-12-01",
  });
  assert.equal(closed.job.in_corpus, false);
  assert.deepEqual(closed.warnings.map((w) => w.code), ["job_closed", "cv_not_confirmed"]);

  const expired = fromSaved(saved({ valid_through: "2026-11-30" }), { cvConfirmed: true, today: "2026-12-01" });
  assert.equal(expired.job.in_corpus, false);

  const paste = fromSaved(saved({ origin: "user_paste", public_id: "x", title: "", apply_url: null, jd_text: "JD…" }), {
    cvConfirmed: true,
    today: "2026-12-01",
  });
  assert.equal(paste.source, "text");
  assert.equal(paste.job.origin, "user_paste");
  assert.equal(paste.job.in_corpus, false);
  assert.ok(!paste.warnings.some((w) => w.code === "job_closed"));

  const noGap = fromSaved(saved({}, { gap: null }), { cvConfirmed: true, today: "2026-12-01" });
  assert.deepEqual(noGap.gap, { missing: [], weak: [], strong: [] });
});

test("id trên URL, tên và nhãn dòng lịch sử", () => {
  assert.equal(parseRequestId("123"), 123);
  assert.equal(parseRequestId("0"), null);
  assert.equal(parseRequestId("12a"), null);
  assert.equal(parseRequestId("-5"), null);

  assert.equal(historyTitle({ job_origin: "crawled", job_title: "Backend" }), "Backend");
  assert.equal(historyTitle({ job_origin: "user_paste", job_title: "" }), "JD bạn dán");
  assert.equal(historyTag({ job_origin: "user_paste", job_is_open: null }), "JD dán");
  assert.equal(historyTag({ job_origin: "crawled", job_is_open: false }), "Đã đóng");
  assert.equal(historyTag({ job_origin: "crawled", job_is_open: true }), null);
});
