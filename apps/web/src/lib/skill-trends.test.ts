// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { deltaText, shareText, trendInfo } from "./skill-trends.ts";

test("nhãn xu hướng theo AC: Đang tăng / Đang giảm / Chưa đủ bằng chứng", () => {
  assert.equal(trendInfo("up").label, "Đang tăng");
  assert.equal(trendInfo("down").label, "Đang giảm");
  assert.equal(trendInfo("stable").label, "Chưa đủ bằng chứng");
  assert.equal(trendInfo("insufficient").label, "Chưa đủ bằng chứng");
  assert.match(trendInfo("stable").hint, /sai số/);
  assert.match(trendInfo("insufficient").hint, /dưới 10 tin/);
  assert.equal(trendInfo("la").label, "Chưa đủ bằng chứng");
  assert.deepEqual(["up", "down", "stable"].map((c) => trendInfo(c).tone), ["up", "down", "neutral"]);
});

test("Share và ΔShare ra chữ: ví dụ Python 28,0% → 30,0%", () => {
  assert.equal(shareText(0.28), "28,0%");
  assert.equal(shareText(0.3), "30,0%");
  assert.equal(deltaText(0.02), "+2,0 điểm %");
  assert.equal(deltaText(-0.015), "−1,5 điểm %");
  assert.equal(deltaText(0), "0,0 điểm %");
  assert.equal(deltaText(null), null);
});
