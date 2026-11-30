import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { countByUiStatus, filterJobs, myJobsHref, parseMyJobsFilter } from "./my-jobs.ts";

describe("parseMyJobsFilter", () => {
  it("thiếu tham số → all", () => {
    assert.equal(parseMyJobsFilter(undefined), "all");
  });
  it("giá trị hợp lệ giữ nguyên", () => {
    assert.equal(parseMyJobsFilter("draft"), "draft");
    assert.equal(parseMyJobsFilter("open"), "open");
    assert.equal(parseMyJobsFilter("closed"), "closed");
  });
  it("mảng lấy phần tử đầu", () => {
    assert.equal(parseMyJobsFilter(["closed", "open"]), "closed");
  });
  it("giá trị lạ → all", () => {
    assert.equal(parseMyJobsFilter("expired"), "all");
    assert.equal(parseMyJobsFilter(""), "all");
    assert.equal(parseMyJobsFilter([]), "all");
  });
});

const rows = [
  { id: 1, ui_status: "draft" as const },
  { id: 2, ui_status: "open" as const },
  { id: 3, ui_status: "open" as const },
  { id: 4, ui_status: "closed" as const },
];

describe("countByUiStatus", () => {
  it("đếm từng tab và tổng", () => {
    assert.deepEqual(countByUiStatus(rows), { all: 4, draft: 1, open: 2, closed: 1 });
  });
  it("danh sách rỗng → toàn 0", () => {
    assert.deepEqual(countByUiStatus([]), { all: 0, draft: 0, open: 0, closed: 0 });
  });
  it("ui_status lạ chỉ tính vào tổng", () => {
    const odd = [{ ui_status: "archived" }] as unknown as Parameters<typeof countByUiStatus>[0];
    assert.deepEqual(countByUiStatus(odd), { all: 1, draft: 0, open: 0, closed: 0 });
  });
});

describe("filterJobs", () => {
  it("all trả bản sao đủ dòng", () => {
    const out = filterJobs(rows, "all");
    assert.deepEqual(out, rows);
    assert.notEqual(out, rows);
  });
  it("lọc theo tab", () => {
    assert.deepEqual(
      filterJobs(rows, "open").map((r) => r.id),
      [2, 3],
    );
    assert.deepEqual(
      filterJobs(rows, "draft").map((r) => r.id),
      [1],
    );
    assert.deepEqual(
      filterJobs(rows, "closed").map((r) => r.id),
      [4],
    );
  });
});

describe("myJobsHref", () => {
  it("all bỏ tham số", () => {
    assert.equal(myJobsHref("all"), "/hr/tin-tuyen-dung");
  });
  it("tab khác thêm ?trang-thai=", () => {
    assert.equal(myJobsHref("draft"), "/hr/tin-tuyen-dung?trang-thai=draft");
    assert.equal(myJobsHref("closed"), "/hr/tin-tuyen-dung?trang-thai=closed");
  });
});
