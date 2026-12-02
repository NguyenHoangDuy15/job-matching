// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { employmentLabel } from "./format.ts";

test("loại hợp đồng: mã schema.org ra tiếng Việt, chữ tự do giữ nguyên", () => {
  assert.equal(employmentLabel("FULL_TIME"), "Toàn thời gian");
  assert.equal(employmentLabel("PART_TIME"), "Bán thời gian");
  assert.equal(employmentLabel("INTERN"), "Thực tập");
  assert.equal(employmentLabel("Contract"), "Hợp đồng");
  assert.equal(employmentLabel("full time"), "Toàn thời gian");
  assert.equal(employmentLabel("Full time, permanent"), "Full time, permanent");
  assert.equal(employmentLabel("  "), null);
  assert.equal(employmentLabel(null), null);
});
