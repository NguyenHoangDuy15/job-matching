// Trang "Địa phương & lương" (S7-H02 · US-28 · docs/ui/wireframe_region_salary.png).
// Dữ liệu: api.v_region_salary (migration 0036): tỉnh × nhóm nghề, ngày mới nhất; p25–p75 null khi < 20 tin
// có lương. Import có đuôi .ts để `node --test` chạy được.
import { JOB_FAMILIES } from "./skill-hot.ts";

export type RegionRow = {
  snapshot_date: string;
  province_code: number;
  province: string;
  region: string | null;
  job_family_id: number;
  job_family: string | null;
  n_open: number;
  n_with_salary: number;
  disclosure_rate_pct: number;
  p25_vnd: number | null;
  p50_vnd: number | null;
  p75_vnd: number | null;
};

export const REGION_PATH = "/dia-phuong-luong";
/** Số tỉnh hiện sẵn trong danh sách; còn lại gom vào một dòng mở được (wireframe S6-H09 màn 1). */
export const TOP_PROVINCES = 6;
/** Ngưỡng ẩn lương (mart.refresh_region_salary, 0036): dưới số này web chỉ hiện số tin. */
export const MIN_SALARY_N = 20;
/** Số tỉnh, thành sau sáp nhập 2025 (core.provinces). */
export const TOTAL_PROVINCES = 34;

export type RegionParams = { family: number; province: number | null };

type RawParams = Record<string, string | string[] | undefined>;
const first = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

/** /dia-phuong-luong?nhom=1&tinh=79 — giá trị lạ bị bỏ. */
export function parseRegionParams(raw: RawParams): RegionParams {
  const nhom = first(raw.nhom);
  const tinh = first(raw.tinh);
  return {
    family: nhom !== "" && JOB_FAMILIES.some((f) => f.id === Number(nhom)) ? Number(nhom) : 0,
    province: /^\d{1,3}$/.test(tinh) && Number(tinh) > 0 ? Number(tinh) : null,
  };
}

export function regionHref(p: RegionParams): string {
  const q: string[] = [];
  if (p.family !== 0) q.push(`nhom=${p.family}`);
  if (p.province != null) q.push(`tinh=${p.province}`);
  return `${REGION_PATH}${q.length ? `?${q.join("&")}` : ""}`;
}

/** Các tỉnh của một nhóm nghề, nhiều tin trước (hòa thì theo tên); bỏ tỉnh 0 tin. */
export function provincesOf(rows: RegionRow[], family: number): RegionRow[] {
  return rows
    .filter((r) => r.job_family_id === family && r.n_open > 0)
    .sort((a, b) => b.n_open - a.n_open || a.province.localeCompare(b.province, "vi"));
}

/**
 * Số tóm tắt cho thẻ đầu trang. Một tin ở 2 tỉnh được tính cho cả hai, nên tổng theo tỉnh lớn hơn số tin
 * thật một chút: % tập trung và % ghi lương tính trên tổng theo tỉnh (ghi rõ "theo tỉnh" trên trang).
 */
export function regionSummary(provinces: RegionRow[]) {
  const total = provinces.reduce((s, r) => s + r.n_open, 0);
  const withSalary = provinces.reduce((s, r) => s + r.n_with_salary, 0);
  const top2 = provinces.slice(0, 2).reduce((s, r) => s + r.n_open, 0);
  return {
    provinceCount: provinces.length,
    total,
    top2Share: total ? top2 / total : 0,
    top2Names: provinces.slice(0, 2).map((r) => r.province),
    disclosure: total ? withSalary / total : 0,
    withSalaryProvinces: provinces.filter((r) => r.p50_vnd != null).length,
  };
}

/** Trục lương: bội của 15 triệu phủ hết P75 (ít nhất 30 triệu), mốc mỗi 15 triệu. */
export function salaryAxis(rows: Pick<RegionRow, "p75_vnd">[]): { max: number; ticks: number[] } {
  const top = Math.max(0, ...rows.map((r) => r.p75_vnd ?? 0));
  const step = 15_000_000;
  const max = Math.max(2 * step, Math.ceil(top / step) * step);
  const ticks: number[] = [];
  for (let v = 0; v <= max; v += step) ticks.push(v);
  return { max, ticks };
}

/** 21_500_000 → "21,5"; 15_000_000 → "15". Đơn vị triệu đồng. */
export function millions(v: number): string {
  return (Math.round(v / 100_000) / 10).toLocaleString("vi-VN", { maximumFractionDigits: 1 });
}

/** "15 – 21,5 – 32,5 tr" hoặc null khi lương đã bị ẩn (< 20 tin có lương). */
export function salaryRangeText(r: Pick<RegionRow, "p25_vnd" | "p50_vnd" | "p75_vnd">): string | null {
  if (r.p25_vnd == null || r.p50_vnd == null || r.p75_vnd == null) return null;
  return `${millions(r.p25_vnd)} – ${millions(r.p50_vnd)} – ${millions(r.p75_vnd)} tr`;
}

/** Bảng chi tiết một tỉnh: dòng "mọi nhóm" + từng nhóm nghề có tin, nhiều tin trước. */
export function provinceDetail(rows: RegionRow[], code: number): { all: RegionRow | null; families: RegionRow[] } {
  const mine = rows.filter((r) => r.province_code === code);
  return {
    all: mine.find((r) => r.job_family_id === 0) ?? null,
    families: mine.filter((r) => r.job_family_id !== 0 && r.n_open > 0).sort((a, b) => b.n_open - a.n_open),
  };
}

/** Link sang trang Việc làm lọc theo tỉnh (lib/jobs/filters.ts nhận ?tinh=). */
export const jobsInProvince = (code: number) => `/viec-lam?tinh=${code}`;
