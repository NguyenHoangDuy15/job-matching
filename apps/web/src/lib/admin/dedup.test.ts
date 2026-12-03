import { test } from "node:test";
import assert from "node:assert/strict";
import {
  DEDUP_MAX_NOTE,
  adminDedupErrorMessage,
  buildDedupHref,
  buildLineDiff,
  fieldsDiffer,
  formatDedupSalary,
  formatSimilarityPct,
  parseDedupParams,
  sanitizeDedupNote,
  sanitizeJobText,
} from "./dedup.ts";

test("parseDedupParams và buildDedupHref: mặc định pending trang 1", () => {
  assert.deepEqual(parseDedupParams({}), { status: "pending", page: 1 });
  assert.deepEqual(parseDedupParams({ "trang-thai": "merged", trang: "3" }), {
    status: "merged",
    page: 3,
  });
  assert.deepEqual(parseDedupParams({ "trang-thai": "invalid", trang: "0" }), {
    status: "pending",
    page: 1,
  });
  assert.equal(buildDedupHref("pending", 1), "/admin/tin-nghi-trung");
  assert.equal(buildDedupHref("distinct", 2), "/admin/tin-nghi-trung?trang-thai=distinct&trang=2");
});

test("sanitizeJobText: bỏ thẻ script/HTML an toàn, giữ xuống dòng dễ đọc", () => {
  const dirty = "<p>Backend Python</p><script>alert(1)</script><ul><li>FastAPI</li><li>PostgreSQL</li></ul>";
  const clean = sanitizeJobText(dirty);
  assert.equal(clean.includes("<script>"), false);
  assert.equal(clean.includes("alert(1)"), false);
  assert.equal(clean.includes("Backend Python"), true);
  assert.equal(clean.includes("FastAPI"), true);
});

test("buildLineDiff và fieldsDiffer: đánh dấu đúng dòng khác biệt giữa 2 tin", () => {
  assert.equal(fieldsDiffer("Backend Python", "  backend   python "), false);
  assert.equal(fieldsDiffer("Backend Python", "Backend Go"), true);

  const { linesA, linesB } = buildLineDiff(
    "Kinh nghiệm 3 năm Python\nLàm việc tại Hà Nội",
    "Kinh nghiệm 3 năm Python\nLàm việc tại TP.HCM",
  );
  assert.equal(linesA[0].different, false);
  assert.equal(linesA[1].different, true);
  assert.equal(linesB[0].different, false);
  assert.equal(linesB[1].different, true);
});

test("formatDedupSalary, formatSimilarityPct, sanitizeDedupNote và adminDedupErrorMessage", () => {
  assert.equal(formatDedupSalary(null, 20_000_000, 35_000_000, false), "20 triệu – 35 triệu VND");
  assert.equal(formatDedupSalary(null, null, null, true), "Thỏa thuận");
  assert.equal(formatSimilarityPct(0.824), "82.4%");

  assert.deepEqual(sanitizeDedupNote("   "), { ok: true, value: null });
  assert.equal(sanitizeDedupNote("a".repeat(DEDUP_MAX_NOTE + 1)).ok, false);

  assert.match(adminDedupErrorMessage({ code: "40001" }), /quản trị viên khác/);
  assert.match(adminDedupErrorMessage({ code: "42501" }), /quyền quản trị/);
  assert.match(adminDedupErrorMessage({ code: "P0002" }), /Không tìm thấy/);
});
