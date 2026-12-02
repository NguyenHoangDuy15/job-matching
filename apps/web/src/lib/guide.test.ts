// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { guideHref, guideRole } from "./guide.ts";

test("vai trò hướng dẫn: URL trước, rồi tới vai trò đăng nhập; khách xem phần người tìm việc", () => {
  assert.equal(guideRole(undefined, null), "nguoi-tim-viec");
  assert.equal(guideRole(undefined, { role: "hr" }), "nha-tuyen-dung");
  assert.equal(guideRole(undefined, { role: "admin" }), "quan-tri");
  assert.equal(guideRole(undefined, { role: "seeker", status: "pending_hr" }), "nha-tuyen-dung");
  assert.equal(guideRole("quan-tri", { role: "seeker" }), "quan-tri");
  assert.equal(guideRole(["nha-tuyen-dung"], null), "nha-tuyen-dung");
  assert.equal(guideRole("abc", { role: "seeker", status: "active" }), "nguoi-tim-viec");
});

test("link tab: vai trò mặc định không ghi lên URL", () => {
  assert.equal(guideHref("nguoi-tim-viec", "nguoi-tim-viec"), "/huong-dan#vai-tro");
  assert.equal(guideHref("nha-tuyen-dung", "nguoi-tim-viec"), "/huong-dan?vai-tro=nha-tuyen-dung#vai-tro");
});
