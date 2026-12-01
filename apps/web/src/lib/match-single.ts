// Kết quả chấm CV với một JD (S5-H02 · US-20 · docs/api/match-single-jd.md · wireframe_match_jd màn 2).
// Import có đuôi .ts để `node --test` chạy được.
import {
  COMPONENT_KEYS,
  numberVi,
  type ComponentKey,
  type Components,
  type SkillMatched,
  type SkillMissing,
} from "./match.ts";
import type { SkillGap } from "./skill-gap.ts";

export type SingleWarningCode =
  | "no_skills"
  | "few_skills"
  | "short_jd"
  | "components_dropped"
  | "cv_not_confirmed"
  | "job_closed";

export type SingleWarning = { code: SingleWarningCode | string; message_vi: string; missing?: ComponentKey[] };

export type SingleJob = {
  public_id: string | null;
  /** crawled = tin trên JobMatch; user_paste = JD người dùng dán / tải file (không Lưu, không Ứng tuyển). */
  origin: "crawled" | "user_paste";
  title: string;
  company: string | null;
  provinces: string[];
  work_mode: string;
  seniority: string;
  years_exp_min: number | null;
  valid_through: string | null;
  apply_url: string | null;
  /** true: tin đang mở trong kho, điểm bằng đúng điểm ở Việc phù hợp. */
  in_corpus: boolean;
};

/** 3 nhóm kỹ năng; S5-D02 bổ sung đoạn trích và % thị trường cho từng kỹ năng (lib/skill-gap.ts). */
export type SingleGap = SkillGap;

export type SingleMatchResponse = {
  request_id: number | null;
  cv_id: string;
  source: "job" | "text" | "file";
  job: SingleJob;
  score: number;
  components: Components;
  weights_used: Partial<Record<ComponentKey, number>>;
  explanation: string;
  skills_matched: SkillMatched[];
  skills_missing: SkillMissing[];
  gap: SingleGap;
  warnings: SingleWarning[];
  engine_version: string;
  corpus_size: number;
  latency_ms: number;
  scored_at: string;
  note: string;
};

const pct = (v: number) => `${Math.round(v * 100)}%`;

/** "Kafka, AWS và 1 kỹ năng khác" */
function listNames(names: string[], max = 2): string {
  if (names.length <= max) return names.join(", ");
  return `${names.slice(0, max).join(", ")} và ${names.length - max} kỹ năng khác`;
}

/**
 * Một câu giải thích cho từng thành phần (wireframe màn 2). API chỉ trả một dòng `explanation` chung,
 * nên dựng lại từ số liệu có trong response: K, E là phân vị so với toàn kho tin đang mở.
 */
export function componentSentence(k: ComponentKey, r: Pick<SingleMatchResponse, "components" | "skills_matched" | "skills_missing" | "job">): string {
  const v = r.components[k];
  if (k === "K") {
    return v == null ? "Không tính được điểm từ khóa cho JD này" : `Từ khóa trong CV khớp JD này hơn ${pct(v)} tin đang mở`;
  }
  if (k === "E") {
    return v == null ? "Chưa tính được độ gần nội dung (thiếu vector CV)" : `Nội dung CV gần với JD này hơn ${pct(v)} tin đang mở`;
  }
  if (k === "M") {
    if (v == null) return "JD không nêu kỹ năng nào trong từ điển nên không chấm phần này";
    const req = [...r.skills_matched.filter((s) => s.level === "required"), ...r.skills_missing.filter((s) => s.level === "required")];
    const pref = [...r.skills_matched.filter((s) => s.level === "preferred"), ...r.skills_missing.filter((s) => s.level === "preferred")];
    const reqOk = r.skills_matched.filter((s) => s.level === "required").length;
    const prefOk = r.skills_matched.filter((s) => s.level === "preferred").length;
    const missReq = r.skills_missing.filter((s) => s.level === "required").map((s) => s.skill);
    const strong = r.skills_matched.filter((s) => s.evidence === "strong").length;
    const listed = r.skills_matched.length - strong;
    const parts: string[] = [];
    if (req.length) parts.push(`Khớp ${reqOk}/${req.length} kỹ năng bắt buộc${missReq.length ? ` (thiếu ${listNames(missReq)})` : ""}`);
    if (pref.length) parts.push(`${prefOk}/${pref.length} ưu tiên`);
    if (r.skills_matched.length) parts.push(`${strong} có bằng chứng, ${listed} chưa thể hiện rõ`);
    return parts.join(" · ") || "Chưa khớp kỹ năng nào";
  }
  // X: số năm kinh nghiệm
  const need = r.job.years_exp_min;
  if (v == null) return need == null ? "JD không ghi số năm kinh nghiệm" : "Chưa tính được số năm kinh nghiệm của CV";
  const needText = need != null ? ` (≥ ${numberVi(need, Number.isInteger(need) ? 0 : 1)} năm)` : "";
  return v >= 1 ? `Đủ số năm kinh nghiệm JD yêu cầu${needText}` : `Chưa đủ số năm kinh nghiệm JD yêu cầu${needText}`;
}

/** Cảnh báo về độ tin cậy của điểm (khung đỏ) tách khỏi lời nhắc xác nhận hồ sơ (khung vàng). */
export function splitWarnings(warnings: SingleWarning[]): { score: SingleWarning[]; profile: SingleWarning | null } {
  return {
    score: warnings.filter((w) => w.code !== "cv_not_confirmed"),
    profile: warnings.find((w) => w.code === "cv_not_confirmed") ?? null,
  };
}

/** Thành phần bị bỏ (null), dùng cho dòng "Điểm chỉ dựa trên k/4 thành phần" khi API không gửi warnings. */
export function droppedComponents(c: Components): ComponentKey[] {
  return COMPONENT_KEYS.filter((k) => c[k] == null);
}

/** Tin trên JobMatch còn mở: mới có Lưu việc / Xem tin / Ứng tuyển. JD dán, file, tin đã đóng thì không. */
export function canActOnJob(job: SingleJob): job is SingleJob & { public_id: string } {
  return job.origin === "crawled" && job.in_corpus && job.public_id != null;
}

/** Tiêu đề kết quả: tên tin, hoặc "JD bạn dán" / "File JD" khi không phải tin trên JobMatch. */
export function reportTitle(r: Pick<SingleMatchResponse, "source" | "job">): string {
  if (r.source === "job") return r.job.title;
  return r.job.title?.trim() ? r.job.title : r.source === "file" ? "File JD bạn tải lên" : "JD bạn dán";
}

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh",
  hour: "2-digit",
  minute: "2-digit",
  day: "2-digit",
  month: "2-digit",
});

/** "09:42 27/11" theo giờ Việt Nam. */
export function scoredAtText(iso: string): string {
  const p = Object.fromEntries(TIME_FMT.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return `${p.hour}:${p.minute} ${p.day}/${p.month}`;
}
