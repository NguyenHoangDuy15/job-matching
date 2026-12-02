// Định dạng hiển thị cho thẻ việc làm. Giờ và ngày luôn theo giờ Việt Nam,
// dù trang render trên server Cloudflare ở múi giờ UTC.
const TZ = "Asia/Ho_Chi_Minh";

function million(vnd: number): string {
  return (vnd / 1_000_000).toLocaleString("vi-VN", { maximumFractionDigits: 1 });
}

export function formatSalary(job: {
  salary_min_vnd: number | null;
  salary_max_vnd: number | null;
  salary_raw: string | null;
}): string {
  const { salary_min_vnd: min, salary_max_vnd: max } = job;
  if (min && max) return min === max ? `${million(min)} triệu` : `${million(min)}–${million(max)} triệu`;
  if (min) return `Từ ${million(min)} triệu`;
  if (max) return `Đến ${million(max)} triệu`;
  return job.salary_raw?.trim() || "Thỏa thuận";
}

/** "2026-11-14" → "14/11". Đọc thẳng chuỗi ngày để không lệch múi giờ. */
export function formatDay(isoDate: string): string {
  const [, m, d] = isoDate.split("-");
  return `${d}/${m}`;
}

const updatedFmt = new Intl.DateTimeFormat("vi-VN", {
  timeZone: TZ,
  hour: "2-digit",
  minute: "2-digit",
  day: "2-digit",
  month: "2-digit",
});

/** "02:15 10/11" */
export function formatUpdatedAt(timestamp: string): string {
  const parts = Object.fromEntries(
    updatedFmt.formatToParts(new Date(timestamp)).map((p) => [p.type, p.value]),
  );
  return `${parts.hour}:${parts.minute} ${parts.day}/${parts.month}`;
}

/** Ngày hôm nay ở Việt Nam, dạng "YYYY-MM-DD". */
export function todayVN(now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(now);
}

/** Số ngày từ hôm nay (giờ VN) tới hạn nộp: 0 = hạn chót hôm nay, âm = đã qua. */
export function daysLeft(validThrough: string, today = todayVN()): number {
  return Math.round((Date.parse(validThrough) - Date.parse(today)) / 86_400_000);
}

/** Còn ≤ 3 ngày là hết hạn (giống cột is_expiring_soon của api.v_open_jobs). */
export function isExpiringSoon(validThrough: string | null, today = todayVN()): boolean {
  if (!validThrough) return false;
  const days = daysLeft(validThrough, today);
  return days >= 0 && days <= 3;
}

/** "hạn chót hôm nay", "còn 1 ngày", "còn 12 ngày". */
export function daysLeftLabel(days: number): string {
  if (days <= 0) return "hạn chót hôm nay";
  return `còn ${days} ngày`;
}

/** "20.000.000 – 35.000.000 VND": số đầy đủ để hiện khi rê chuột lên mức lương. */
export function salaryFull(job: { salary_min_vnd: number | null; salary_max_vnd: number | null }): string | null {
  const fmt = (n: number) => n.toLocaleString("vi-VN");
  const { salary_min_vnd: min, salary_max_vnd: max } = job;
  if (min && max) return min === max ? `${fmt(min)} VND` : `${fmt(min)} – ${fmt(max)} VND`;
  if (min) return `Từ ${fmt(min)} VND`;
  if (max) return `Đến ${fmt(max)} VND`;
  return null;
}

const SOURCE_NAMES: Record<string, string> = {
  "vietnamworks.com": "VietnamWorks",
  "topcv.vn": "TopCV",
  "itviec.com": "ITviec",
  "careerviet.vn": "CareerViet",
  "careerlink.vn": "CareerLink",
};

/** Tên trang nguồn lấy từ link tin gốc. */
export function sourceName(url: string | null): string | null {
  if (!url) return null;
  try {
    const host = new URL(url).hostname.replace(/^www\./, "");
    const known = Object.keys(SOURCE_NAMES).find((d) => host === d || host.endsWith(`.${d}`));
    return known ? SOURCE_NAMES[known] : host;
  } catch {
    return null;
  }
}

// Loại hợp đồng lấy nguyên từ tin gốc (schema.org employmentType: FULL_TIME, INTERN…, đôi khi là chữ tự do).
const EMPLOYMENT_LABELS: Record<string, string> = {
  full_time: "Toàn thời gian",
  part_time: "Bán thời gian",
  contract: "Hợp đồng",
  contractor: "Hợp đồng",
  temporary: "Thời vụ",
  intern: "Thực tập",
  internship: "Thực tập",
  freelance: "Tự do",
};

/** "FULL_TIME" → "Toàn thời gian"; chữ tự do không nhận ra thì giữ nguyên; rỗng → null. */
export function employmentLabel(raw: string | null): string | null {
  const text = raw?.trim();
  if (!text) return null;
  return EMPLOYMENT_LABELS[text.toLowerCase().replace(/[\s-]+/g, "_")] ?? text;
}
