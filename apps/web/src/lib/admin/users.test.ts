import { test } from "node:test";
import assert from "node:assert/strict";
import {
  ADMIN_USERS_DEFAULT_LIMIT,
  ADMIN_USERS_MAX_LIMIT,
  MAX_LOCK_REASON,
  adminUserErrorMessage,
  buildAdminUsersHref,
  escapeIlikePattern,
  paginationRange,
  parseAdminUsersParams,
  totalPages,
  validateLockReason,
} from "./users.ts";

test("parseAdminUsersParams: chuẩn hóa email lowercase, lọc hợp lệ và chặn limit > 100", () => {
  const parsed = parseAdminUsersParams({
    q: "  Alice@Example.VN  ",
    "vai-tro": "hr",
    "trang-thai": "locked",
    trang: "3",
    "gioi-han": "500",
  });
  assert.deepEqual(parsed, {
    q: "alice@example.vn",
    role: "hr",
    status: "locked",
    page: 3,
    pageSize: ADMIN_USERS_MAX_LIMIT,
  });

  const fallback = parseAdminUsersParams({
    "vai-tro": "superuser",
    "trang-thai": "deleted",
    trang: "-2",
    "gioi-han": "0",
  });
  assert.deepEqual(fallback, {
    q: "",
    role: "all",
    status: "all",
    page: 1,
    pageSize: ADMIN_USERS_DEFAULT_LIMIT,
  });
});

test("escapeIlikePattern: escape %, _, \\ tránh wildcard injection", () => {
  assert.equal(escapeIlikePattern("user_100%@x\\y.vn"), "user\\_100\\%@x\\\\y.vn");
  assert.equal(escapeIlikePattern("abc@gmail.com"), "abc@gmail.com");
});

test("paginationRange, totalPages và buildAdminUsersHref", () => {
  assert.deepEqual(paginationRange(1, 20), { from: 0, to: 19 });
  assert.deepEqual(paginationRange(3, 20), { from: 40, to: 59 });
  assert.equal(totalPages(0, 20), 1);
  assert.equal(totalPages(41, 20), 3);

  assert.equal(buildAdminUsersHref({ q: "", role: "all", status: "all", page: 1 }), "/admin/nguoi-dung");
  assert.equal(
    buildAdminUsersHref({ q: "  Test@X.VN ", role: "hr", status: "locked", page: 2 }),
    "/admin/nguoi-dung?q=test%40x.vn&vai-tro=hr&trang-thai=locked&trang=2",
  );
});

test("validateLockReason: bắt buộc có lý do và giới hạn 500 ký tự", () => {
  assert.equal(validateLockReason("   ").ok, false);
  assert.equal(validateLockReason("x".repeat(MAX_LOCK_REASON + 1)).ok, false);
  assert.deepEqual(validateLockReason("  Spam\r\nnhiều lần\u0000 "), {
    ok: true,
    value: "Spam\nnhiều lần",
  });
});

test("adminUserErrorMessage: dịch đủ mã lỗi RPC 0044 sang tiếng Việt", () => {
  assert.match(adminUserErrorMessage({ code: "42501" }), /quyền quản trị/);
  assert.match(adminUserErrorMessage({ code: "P0002" }), /Không tìm thấy/);
  assert.match(adminUserErrorMessage({ code: "22023", message: "hr role requires organization" }), /công ty/);
  assert.match(
    adminUserErrorMessage({ code: "22023", message: "cannot demote last active admin" }),
    /cuối cùng/,
  );
  assert.match(
    adminUserErrorMessage({ code: "22023", message: "admin cannot lock own account" }),
    /chính mình/,
  );
  assert.match(adminUserErrorMessage({ code: "22023", message: "lock reason is required" }), /lý do/);
  assert.match(adminUserErrorMessage({ code: "PGRST205" }), /0044/);
});
