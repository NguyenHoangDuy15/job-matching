// Bảng kỹ năng 3 nhóm của Chấm độ khớp (S5-H03 · US-21 · wireframe_match_jd màn 3).
// Dữ liệu: `gap` của POST /match/single-jd. Đoạn trích JD / CV và % thị trường do S5-D02 (Duy) bổ sung:
// các trường đó để tùy chọn, chưa có thì bảng hiện chữ thay thế. Import có đuôi .ts để `node --test` chạy được.
import type { SkillMatched, SkillMissing } from "./match.ts";

/** Phần S5-D02 thêm cho từng kỹ năng (tên trường theo wireframe S4-H08, chờ Duy chốt). */
export type GapExtra = {
  /** Câu trong JD có nhắc kỹ năng. */
  jd_snippet?: string | null;
  /** Câu trong CV (văn bản đã che PII) có nhắc kỹ năng hoặc kỹ năng dùng để khớp (`via`). */
  cv_snippet?: string | null;
  /** Mục CV chứa câu trích: experience | project | skills | summary | education… */
  cv_section?: string | null;
  /** Tỉ lệ tin đang mở cùng nhóm nghề có yêu cầu kỹ năng (mart.skill_weekly.share, 0–1). */
  market_share?: number | null;
  /** Nhóm nghề dùng để tính tỉ lệ, null = mọi nhóm nghề. */
  market_family?: string | null;
};

export type GapMatched = SkillMatched & GapExtra;
export type GapMissing = SkillMissing & GapExtra;
export type SkillGap = { missing: GapMissing[]; weak: GapMatched[]; strong: GapMatched[] };

export type GapGroup = "missing" | "weak" | "strong";
export type GapItem = (GapMissing & { group: "missing" }) | (GapMatched & { group: "weak" | "strong" });

export const GAP_GROUP_INFO: Record<GapGroup, { title: string; hint: string }> = {
  missing: { title: "Còn thiếu", hint: "CV chưa có kỹ năng này hoặc kỹ năng liên quan" },
  weak: { title: "Có nhưng chưa thể hiện rõ", hint: "CV chỉ liệt kê, bạn tự thêm, hoặc khớp qua kỹ năng liên quan" },
  strong: { title: "Có bằng chứng", hint: "Có trong kinh nghiệm / dự án của CV" },
};

const levelRank = (l: "required" | "preferred") => (l === "required" ? 0 : 1);

/** Bắt buộc trước; cùng mức thì kỹ năng thị trường cần nhiều hơn lên trước; cuối cùng theo tên. */
function byImportance(a: GapExtra & { level: "required" | "preferred"; skill: string }, b: typeof a): number {
  return (
    levelRank(a.level) - levelRank(b.level) ||
    (b.market_share ?? -1) - (a.market_share ?? -1) ||
    a.skill.localeCompare(b.skill, "vi")
  );
}

/**
 * 3 nhóm theo thứ tự Còn thiếu → Chưa thể hiện rõ → Có bằng chứng; bắt buộc còn thiếu luôn ở đầu bảng.
 * `onlyRequired`: bộ lọc "Chỉ bắt buộc". Nhóm rỗng vẫn trả về để bảng hiện "(0)".
 */
export function gapGroups(gap: SkillGap, onlyRequired = false): { group: GapGroup; items: GapItem[] }[] {
  const keep = <T extends { level: "required" | "preferred" }>(xs: T[]) => (onlyRequired ? xs.filter((x) => x.level === "required") : xs);
  return [
    { group: "missing", items: keep(gap.missing).sort(byImportance).map((s) => ({ ...s, group: "missing" as const })) },
    { group: "weak", items: keep(gap.weak).sort(byImportance).map((s) => ({ ...s, group: "weak" as const })) },
    { group: "strong", items: keep(gap.strong).sort(byImportance).map((s) => ({ ...s, group: "strong" as const })) },
  ];
}

export function gapCounts(gap: SkillGap): { all: number; required: number } {
  const all = [...gap.missing, ...gap.weak, ...gap.strong];
  return { all: all.length, required: all.filter((s) => s.level === "required").length };
}

/** Nhãn nhỏ cạnh tên kỹ năng ở nhóm "chưa thể hiện rõ": vì sao chưa rõ. */
export function weakReason(s: SkillMatched): string | null {
  if (s.relation !== "exact" && s.via) return `qua ${s.via}`;
  if (s.evidence === "listed") return "chỉ liệt kê";
  if (s.evidence === "user_added") return "bạn tự thêm";
  return null;
}

const SECTION_VI: Record<string, string> = {
  experience: "Kinh nghiệm",
  project: "Dự án",
  projects: "Dự án",
  skills: "Kỹ năng",
  summary: "Giới thiệu",
  education: "Học vấn",
  certificates: "Chứng chỉ",
};

export function sectionLabel(section: string | null | undefined): string | null {
  if (!section) return null;
  return SECTION_VI[section.toLowerCase()] ?? section;
}

/** Cột "Trong CV" khi API chưa gửi đoạn trích: nói đúng điều đã biết từ mức bằng chứng. */
export function cvFallback(item: GapItem): string {
  if (item.group === "missing") return "Không thấy trong CV";
  if (item.relation !== "exact" && item.via) return `Có kỹ năng liên quan: ${item.via}`;
  if (item.evidence === "listed") return "Có trong mục Kỹ năng của CV";
  if (item.evidence === "user_added") return "Bạn tự thêm ở Hồ sơ CV";
  return "Có trong kinh nghiệm / dự án";
}

/** Cột "Làm gì tiếp" (wireframe màn 3). `addHref` = link thêm kỹ năng vào hồ sơ. */
export function nextStep(item: GapItem): { text: string; link: boolean } | null {
  if (item.group === "strong") return null;
  if (item.group === "missing") return { text: "Đã dùng thật? Thêm vào Hồ sơ CV", link: true };
  if (item.relation !== "exact" && item.via) return { text: "Được tính một phần điểm (kỹ năng liên quan)", link: false };
  if (item.evidence === "user_added") return { text: "Thêm một câu dẫn chứng vào CV khi tải bản mới", link: false };
  return { text: 'Thêm 1 câu vào Kinh nghiệm / Dự án để thành "có bằng chứng"', link: false };
}

/** "31% tin" · null khi API chưa gửi. */
export function shareText(share: number | null | undefined): string | null {
  if (share == null || Number.isNaN(share)) return null;
  const p = share * 100;
  return `${p > 0 && p < 1 ? "<1" : Math.round(p)}% tin`;
}

/**
 * Tách đoạn trích để tô vàng tên kỹ năng (không phân biệt hoa thường, nhiều lần).
 * `terms`: tên kỹ năng và kỹ năng dùng để khớp (via). Trả các mảnh liên tiếp, ghép lại đúng bằng `text`.
 */
export function highlightParts(text: string, terms: (string | null | undefined)[]): { text: string; hit: boolean }[] {
  const words = [...new Set(terms.filter((t): t is string => !!t && t.trim().length > 0))].sort((a, b) => b.length - a.length);
  if (!words.length) return [{ text, hit: false }];
  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const re = new RegExp(`(${escaped.join("|")})`, "gi");
  return text
    .split(re)
    .filter((part) => part !== "")
    .map((part) => ({ text: part, hit: words.some((w) => w.toLowerCase() === part.toLowerCase()) }));
}
