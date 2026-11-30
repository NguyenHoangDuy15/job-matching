import assert from "node:assert/strict";
import { test } from "node:test";
import { hrRequestErrorMessage, parseHrStatusFilter, validateHrFields } from "./hr-request.ts";

test("parseHrStatusFilter: mặc định chờ duyệt, nhận đúng các giá trị hợp lệ", () => {
  assert.equal(parseHrStatusFilter(undefined), "pending");
  assert.equal(parseHrStatusFilter("approved"), "approved");
  assert.equal(parseHrStatusFilter("rejected"), "rejected");
  assert.equal(parseHrStatusFilter("all"), "all");
  assert.equal(parseHrStatusFilter(["rejected", "approved"]), "rejected");
  assert.equal(parseHrStatusFilter("xoa-het"), "pending");
});

test("hrRequestErrorMessage: ưu tiên mã nghiệp vụ trong message", () => {
  assert.equal(
    hrRequestErrorMessage({ code: "P0001", message: "HR_REQUEST_PENDING" }),
    "Bạn đã có một yêu cầu đang chờ duyệt. Vui lòng đợi admin xem xét.",
  );
  assert.equal(
    hrRequestErrorMessage({ code: "P0001", message: "HR_ALREADY_HR" }),
    "Tài khoản này đã là nhà tuyển dụng.",
  );
  assert.match(
    hrRequestErrorMessage({ code: "P0001", message: "HR_REQUEST_ALREADY_REVIEWED" }),
    /đã được xử lý/,
  );
});

test("hrRequestErrorMessage: map errcode Postgres, còn lại là lỗi chung", () => {
  assert.equal(hrRequestErrorMessage({ code: "42501", message: "forbidden" }), "Bạn không có quyền thực hiện thao tác này.");
  assert.equal(hrRequestErrorMessage({ code: "22023" }), "Thiếu tên công ty hoặc email công việc.");
  assert.equal(hrRequestErrorMessage({ code: "P0002" }), "Không tìm thấy yêu cầu.");
  assert.equal(hrRequestErrorMessage({ code: "XX000" }), "Có lỗi xảy ra, hãy thử lại sau ít phút.");
  assert.equal(hrRequestErrorMessage(null), "Có lỗi xảy ra, hãy thử lại sau ít phút.");
});

test("validateHrFields: chấp nhận form hợp lệ, website và chức vụ có thể để trống", () => {
  const ok = { companyName: "Công ty A", website: "", workEmail: "hr@a.vn", position: "" };
  assert.equal(validateHrFields(ok), null);
  assert.equal(validateHrFields({ ...ok, website: "https://a.vn" }), null);
});

test("validateHrFields: báo lỗi theo thứ tự các trường", () => {
  const ok = { companyName: "Công ty A", website: "", workEmail: "hr@a.vn", position: "" };
  assert.equal(validateHrFields({ ...ok, companyName: "" }), "Vui lòng nhập tên công ty.");
  assert.match(validateHrFields({ ...ok, companyName: "x".repeat(201) }) ?? "", /quá dài/);
  assert.equal(validateHrFields({ ...ok, workEmail: "hr@" }), "Email công việc không hợp lệ.");
  assert.equal(validateHrFields({ ...ok, workEmail: "" }), "Email công việc không hợp lệ.");
  assert.match(validateHrFields({ ...ok, website: "a.vn" }) ?? "", /http/);
  assert.match(validateHrFields({ ...ok, position: "x".repeat(101) }) ?? "", /Chức vụ/);
});
