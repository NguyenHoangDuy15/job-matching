// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  hotHref,
  parseHotParams,
  pickWeek,
  sampleSize,
  seriesOf,
  topSkills,
  weekLabel,
  weeksOf,
  type SkillWeekRow,
} from "./skill-hot.ts";

const row = (week: string, skill: string, share: number, extra: Partial<SkillWeekRow> = {}): SkillWeekRow => ({
  week_start: week,
  job_family_id: 0,
  skill_id: skill,
  skill: skill.toUpperCase(),
  n_open: 1711,
  volume: Math.round(share * 1711),
  share,
  delta_share: null,
  ci_low: share - 0.02,
  ci_high: share + 0.02,
  trend_label: "stable",
  kind: "hard",
  ...extra,
});

const rows = [
  row("2026-11-23", "python", 0.18),
  row("2026-11-30", "python", 0.187),
  row("2026-11-30", "communication", 0.476, { kind: "soft" }),
  row("2026-11-30", "java", 0.12),
  row("2026-11-30", "sql", 0.12, { volume: 210 }),
  row("2026-11-16", "python", 0.17),
];

test("URL: giá trị lạ bị bỏ, mặc định mọi nhóm nghề, ẩn kỹ năng mềm; ghi lại đúng", () => {
  assert.deepEqual(parseHotParams({}), { family: 0, week: null, skill: null, soft: false });
  assert.deepEqual(parseHotParams({ nhom: "5", tuan: "2026-11-23", "ky-nang": "python", mem: "1" }), {
    family: 5,
    week: "2026-11-23",
    skill: "python",
    soft: true,
  });
  assert.equal(parseHotParams({ nhom: "42" }).family, 0);
  assert.equal(parseHotParams({ tuan: "30/11" }).week, null);
  assert.equal(parseHotParams({ "ky-nang": "<script>" }).skill, null);
  assert.equal(hotHref({ family: 0, week: null, skill: null, soft: false }), "/ky-nang-hot");
  assert.equal(
    hotHref({ family: 5, week: "2026-11-23", skill: "python", soft: true }),
    "/ky-nang-hot?nhom=5&tuan=2026-11-23&ky-nang=python&mem=1",
  );
});

test("tuần: mới nhất trước, chọn tuần có số liệu, cỡ mẫu và nhãn tuần", () => {
  assert.deepEqual(weeksOf(rows), ["2026-11-30", "2026-11-23", "2026-11-16"]);
  assert.equal(pickWeek(weeksOf(rows), "2026-11-23"), "2026-11-23");
  assert.equal(pickWeek(weeksOf(rows), "2025-01-06"), "2026-11-30");
  assert.equal(pickWeek([], null), null);
  assert.equal(sampleSize(rows, "2026-11-30"), 1711);
  assert.equal(weekLabel("2026-11-30"), "30/11");
  assert.equal(weekLabel("2026-11-30", true), "30/11 – 06/12");
});

test("top theo Share, mặc định bỏ kỹ năng mềm, hòa Share thì Volume lớn trước; chuỗi xu hướng cũ → mới", () => {
  assert.deepEqual(topSkills(rows, "2026-11-30", { soft: false }).map((r) => r.skill_id), ["python", "sql", "java"]);
  assert.equal(topSkills(rows, "2026-11-30", { soft: true })[0].skill_id, "communication");
  assert.equal(topSkills(rows, "2026-11-30", { soft: true, limit: 2 }).length, 2);
  // View cũ chưa có kind: không lọc được, coi như kỹ năng chuyên môn
  assert.equal(topSkills([row("2026-11-30", "x", 0.5, { kind: undefined })], "2026-11-30", { soft: false }).length, 1);
  assert.deepEqual(seriesOf(rows, "python").map((r) => r.week_start), ["2026-11-16", "2026-11-23", "2026-11-30"]);
});
