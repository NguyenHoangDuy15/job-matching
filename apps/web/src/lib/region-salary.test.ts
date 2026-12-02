// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  jobsInProvince,
  millions,
  parseRegionParams,
  provinceDetail,
  provincesOf,
  regionHref,
  regionSummary,
  salaryAxis,
  salaryRangeText,
  type RegionRow,
} from "./region-salary.ts";

const r = (code: number, province: string, fam: number, n: number, nSal: number, p?: [number, number, number]): RegionRow => ({
  snapshot_date: "2026-12-02",
  province_code: code,
  province,
  region: null,
  job_family_id: fam,
  job_family: null,
  n_open: n,
  n_with_salary: nSal,
  disclosure_rate_pct: n ? Math.round((nSal / n) * 10000) / 100 : 0,
  p25_vnd: p ? p[0] : null,
  p50_vnd: p ? p[1] : null,
  p75_vnd: p ? p[2] : null,
});

// Số thật 02/12 (wireframe S6-H09)
const rows = [
  r(79, "TP. Hồ Chí Minh", 0, 630, 254, [11_500_000, 16_500_000, 31_750_000]),
  r(1, "Hà Nội", 0, 824, 393, [15_000_000, 21_500_000, 32_500_000]),
  r(48, "Đà Nẵng", 0, 45, 25, [10_000_000, 17_500_000, 50_940_000]),
  r(31, "Hải Phòng", 0, 22, 11),
  r(2, "Tỉnh trống", 0, 0, 0),
  r(1, "Hà Nội", 1, 70, 34, [20_000_000, 28_000_000, 40_000_000]),
  r(1, "Hà Nội", 3, 30, 14),
  r(1, "Hà Nội", 4, 0, 0),
];

test("URL: giá trị lạ bị bỏ, ghi lại đúng", () => {
  assert.deepEqual(parseRegionParams({}), { family: 0, province: null });
  assert.deepEqual(parseRegionParams({ nhom: "5", tinh: "79" }), { family: 5, province: 79 });
  assert.deepEqual(parseRegionParams({ nhom: "42", tinh: "abc" }), { family: 0, province: null });
  assert.equal(regionHref({ family: 0, province: null }), "/dia-phuong-luong");
  assert.equal(regionHref({ family: 1, province: 1 }), "/dia-phuong-luong?nhom=1&tinh=1");
  assert.equal(jobsInProvince(79), "/viec-lam?tinh=79");
});

test("tỉnh theo số tin, bỏ tỉnh 0 tin; tóm tắt tập trung và % ghi lương", () => {
  const p = provincesOf(rows, 0);
  assert.deepEqual(p.map((x) => x.province_code), [1, 79, 48, 31]);
  const s = regionSummary(p);
  assert.equal(s.provinceCount, 4);
  assert.equal(s.total, 1521);
  assert.deepEqual(s.top2Names, ["Hà Nội", "TP. Hồ Chí Minh"]);
  assert.equal(Math.round(s.top2Share * 1000) / 10, 95.6);
  assert.equal(Math.round(s.disclosure * 100), 45);
  assert.equal(s.withSalaryProvinces, 3);
});

test("trục lương bội 15 triệu phủ P75; triệu đồng ra chữ; ẩn lương khi < 20 tin", () => {
  assert.deepEqual(salaryAxis(provincesOf(rows, 0)), { max: 60_000_000, ticks: [0, 15_000_000, 30_000_000, 45_000_000, 60_000_000] });
  assert.equal(salaryAxis([]).max, 30_000_000);
  assert.equal(millions(21_500_000), "21,5");
  assert.equal(millions(15_000_000), "15");
  assert.equal(millions(31_750_000), "31,8");
  assert.equal(salaryRangeText(rows[1]), "15 – 21,5 – 32,5 tr");
  assert.equal(salaryRangeText(rows[3]), null);
});

test("chi tiết một tỉnh: dòng mọi nhóm + nhóm nghề có tin, nhiều tin trước", () => {
  const d = provinceDetail(rows, 1);
  assert.equal(d.all?.n_open, 824);
  assert.deepEqual(d.families.map((x) => x.job_family_id), [1, 3]);
  assert.equal(provinceDetail(rows, 99).all, null);
});
