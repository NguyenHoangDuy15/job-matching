// Trang Chấm độ khớp CV với một tin (S5-H01 · US-20 · docs/ui/wireframe_match_jd.png màn 1).
// 3 cách nhập JD: chọn tin trên JobMatch, dán văn bản, tải file. Import có đuôi .ts để `node --test` chạy được.
// API: POST /match/single-jd (Duy S5-D01); trang gọi thật ở S5-H04. Request dựng sẵn ở đây.

export type JdTab = "tin" | "van-ban" | "tep";

export const JD_TABS: { id: JdTab; label: string }[] = [
  { id: "tin", label: "Chọn tin" },
  { id: "van-ban", label: "Dán JD" },
  { id: "tep", label: "Tải file JD" },
];

/** Ngắn hơn thì thường thiếu phần Yêu cầu, chấm không có nghĩa; dài hơn thì nhiều khả năng dán nhầm cả trang. */
export const JD_MIN_CHARS = 200;
export const JD_MAX_CHARS = 20_000;

export const MATCH_JD_PATH = "/cham-do-khop";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type JdParams = { tab: JdTab; jobId: string | null; cvId: string | null };

type RawParams = Record<string, string | string[] | undefined>;

function first(v: string | string[] | undefined): string {
  return (Array.isArray(v) ? v[0] : v) ?? "";
}

function uuidOrNull(v: string): string | null {
  return UUID_RE.test(v) ? v.toLowerCase() : null;
}

/**
 * /cham-do-khop?tin=<public_id>&cv=<uuid>&cach=van-ban
 * Có `tin` mà không ghi `cach` thì mở tab Chọn tin (đi từ trang chi tiết tin / thẻ Việc phù hợp).
 */
export function parseJdParams(raw: RawParams): JdParams {
  const cach = first(raw.cach);
  const tab: JdTab = JD_TABS.some((t) => t.id === cach) ? (cach as JdTab) : "tin";
  return { tab, jobId: uuidOrNull(first(raw.tin)), cvId: uuidOrNull(first(raw.cv)) };
}

/** Ghi lại lên URL để F5 / gửi link vẫn giữ tin và CV. Văn bản và file không lên URL. */
export function jdHref(p: JdParams): string {
  const q: string[] = [];
  if (p.jobId) q.push(`tin=${p.jobId}`);
  if (p.cvId) q.push(`cv=${p.cvId}`);
  if (p.tab !== "tin") q.push(`cach=${p.tab}`);
  return `${MATCH_JD_PATH}${q.length ? `?${q.join("&")}` : ""}`;
}

/** Gọn khoảng trắng như khi dán từ trang web (nhiều dòng trống, tab), giữ xuống dòng để còn tách section. */
export function normalizeJdText(text: string): string {
  return text
    .replace(/\r\n?/g, "\n")
    .replace(/[ \t\u00a0]+/g, " ")
    .replace(/ *\n */g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export type JdTextCheck = { ok: true; text: string } | { ok: false; error: string };

/** Đếm ký tự sau khi gọn khoảng trắng (đúng như sẽ gửi lên API). */
export function checkJdText(raw: string): JdTextCheck {
  const text = normalizeJdText(raw);
  if (!text) return { ok: false, error: "Hãy dán nội dung JD." };
  if (text.length < JD_MIN_CHARS) {
    return { ok: false, error: `JD quá ngắn (${text.length} ký tự). Hãy dán đủ phần mô tả và yêu cầu, tối thiểu ${JD_MIN_CHARS} ký tự.` };
  }
  if (text.length > JD_MAX_CHARS) {
    return { ok: false, error: `JD quá dài (tối đa ${JD_MAX_CHARS.toLocaleString("vi-VN")} ký tự). Hãy chỉ dán phần mô tả công việc.` };
  }
  return { ok: true, text };
}

export type JdInput =
  | { kind: "job"; publicId: string; title: string }
  | { kind: "text"; text: string }
  | { kind: "file"; file: File };

/**
 * Body cho POST /match/single-jd theo wireframe (chờ Duy chốt ở S5-D01):
 * tin có sẵn → JSON {cv_id, job_public_id}; văn bản → JSON {cv_id, jd_text}; file → multipart {cv_id, file}.
 */
export function toSingleJdBody(cvId: string, input: JdInput): { json: Record<string, string> } | { form: FormData } {
  if (input.kind === "job") return { json: { cv_id: cvId, job_public_id: input.publicId } };
  if (input.kind === "text") return { json: { cv_id: cvId, jd_text: input.text } };
  const form = new FormData();
  form.set("cv_id", cvId);
  form.set("file", input.file, input.file.name);
  return { form };
}

/** Mô tả ngắn cái sẽ được chấm, hiện trên nút / dòng xác nhận. */
export function describeJdInput(input: JdInput): string {
  if (input.kind === "job") return `tin "${input.title}"`;
  if (input.kind === "text") return `JD bạn dán (${input.text.length.toLocaleString("vi-VN")} ký tự)`;
  return `file ${input.file.name}`;
}
