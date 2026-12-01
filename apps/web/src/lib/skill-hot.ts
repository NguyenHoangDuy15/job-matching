// Trang "Kỹ năng hot" (S6-H05 · US-27): top kỹ năng theo Share, lọc nhóm nghề / tuần, xu hướng một kỹ năng.
// Dữ liệu: api.v_skill_weekly (migration 0028 → 0031). Import có đuôi .ts để `node --test` chạy được.

export type SkillWeekRow = {
  week_start: string; // thứ Hai, "2026-11-30"
  job_family_id: number;
  skill_id: string; // slug
  skill: string;
  n_open: number;
  volume: number;
  share: number;
  delta_share: number | null;
  ci_low: number;
  ci_high: number;
  trend_label: string;
  /** Có từ migration 0031; thiếu thì không lọc được kỹ năng mềm. */
  kind?: string | null;
  category?: string | null;
};

/** ref.job_families (seed_reference_data.sql), cùng id với config/job_families.yaml. */
export const JOB_FAMILIES: { id: number; name: string }[] = [
  { id: 0, name: "Mọi nhóm nghề" },
  { id: 1, name: "Backend" },
  { id: 2, name: "Frontend" },
  { id: 3, name: "Fullstack" },
  { id: 4, name: "Mobile" },
  { id: 5, name: "Data & AI" },
  { id: 6, name: "DevOps & Cloud" },
  { id: 7, name: "QA / Tester" },
  { id: 8, name: "Product / BA / Khác" },
];

export const HOT_PATH = "/ky-nang-hot";
export const TOP_LIMIT = 20;

export type HotParams = {
  family: number;
  /** Tuần đang xem; null = tuần mới nhất có số liệu. */
  week: string | null;
  /** Kỹ năng vẽ xu hướng; null = kỹ năng đứng đầu. */
  skill: string | null;
  /** Hiện cả kỹ năng mềm / ngoại ngữ (mặc định ẩn). */
  soft: boolean;
};

type RawParams = Record<string, string | string[] | undefined>;
const first = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

/** /ky-nang-hot?nhom=1&tuan=2026-11-23&ky-nang=python&mem=1 — giá trị lạ bị bỏ. */
export function parseHotParams(raw: RawParams): HotParams {
  const nhom = Number(first(raw.nhom));
  const tuan = first(raw.tuan);
  const kn = first(raw["ky-nang"]);
  return {
    family: JOB_FAMILIES.some((f) => f.id === nhom) && first(raw.nhom) !== "" ? nhom : 0,
    week: /^\d{4}-\d{2}-\d{2}$/.test(tuan) ? tuan : null,
    skill: /^[a-z0-9_]{1,60}$/.test(kn) ? kn : null,
    soft: first(raw.mem) === "1",
  };
}

export function hotHref(p: HotParams): string {
  const q: string[] = [];
  if (p.family !== 0) q.push(`nhom=${p.family}`);
  if (p.week) q.push(`tuan=${p.week}`);
  if (p.skill) q.push(`ky-nang=${p.skill}`);
  if (p.soft) q.push("mem=1");
  return `${HOT_PATH}${q.length ? `?${q.join("&")}` : ""}`;
}

/** Các tuần có số liệu, mới nhất trước. */
export function weeksOf(rows: Pick<SkillWeekRow, "week_start">[]): string[] {
  return [...new Set(rows.map((r) => r.week_start))].sort((a, b) => b.localeCompare(a));
}

/** Tuần được chọn nếu có số liệu, không thì tuần mới nhất. */
export function pickWeek(weeks: string[], wanted: string | null): string | null {
  return wanted && weeks.includes(wanted) ? wanted : (weeks[0] ?? null);
}

/** Kỹ năng mềm / ngoại ngữ (kind = soft). Dòng chưa có kind (view cũ) coi như chuyên môn. */
export const isSoft = (r: Pick<SkillWeekRow, "kind">) => r.kind === "soft";

/** Top kỹ năng của một tuần theo Share giảm dần (hòa thì Volume lớn hơn trước, rồi theo tên). */
export function topSkills(rows: SkillWeekRow[], week: string, opts: { soft: boolean; limit?: number }): SkillWeekRow[] {
  return rows
    .filter((r) => r.week_start === week && (opts.soft || !isSoft(r)))
    .sort((a, b) => b.share - a.share || b.volume - a.volume || a.skill.localeCompare(b.skill, "vi"))
    .slice(0, opts.limit ?? TOP_LIMIT);
}

/** Chuỗi theo tuần (cũ → mới) của một kỹ năng, để vẽ xu hướng. Tuần V < 10 không có dòng (đã ẩn). */
export function seriesOf(rows: SkillWeekRow[], skill: string): SkillWeekRow[] {
  return rows.filter((r) => r.skill_id === skill).sort((a, b) => a.week_start.localeCompare(b.week_start));
}

/** Cỡ mẫu của tuần: N tin mở của nhóm nghề (mọi dòng cùng tuần có cùng n_open). */
export function sampleSize(rows: SkillWeekRow[], week: string): number | null {
  return rows.find((r) => r.week_start === week)?.n_open ?? null;
}

/** "2026-11-30" → "30/11"; `range` → "30/11 – 06/12". Đọc thẳng chuỗi ngày, không lệch múi giờ. */
export function weekLabel(weekStart: string, range = false): string {
  const [y, m, d] = weekStart.split("-").map(Number);
  const start = `${String(d).padStart(2, "0")}/${String(m).padStart(2, "0")}`;
  if (!range) return start;
  const end = new Date(Date.UTC(y, m - 1, d + 6));
  return `${start} – ${String(end.getUTCDate()).padStart(2, "0")}/${String(end.getUTCMonth() + 1).padStart(2, "0")}`;
}
