// Thẻ "Việc phù hợp" trên trang chủ người tìm việc: trạng thái CV quyết định thẻ mời làm gì tiếp.
// Hàm thuần, import có đuôi .ts để `node --test` chạy được.
import { cvLabel } from "./cv-list.ts";
import { matchableCvs } from "./match.ts";

export type HomeCvRow = {
  id: string;
  mime: string;
  original_name: string | null;
  parse_status: string;
  is_primary: boolean;
  created_at: string;
};

export type HomeMatchState =
  | { kind: "none" }
  | { kind: "reading" }
  | { kind: "failed" }
  | { kind: "ready"; cvLabel: string; isPrimary: boolean; readyCount: number };

/**
 * none: chưa có CV · reading: có CV đang đọc, chưa CV nào đọc xong · failed: mọi CV đều lỗi phân tích ·
 * ready: có CV chấm được; CV hiện trên thẻ là CV trang Việc phù hợp sẽ dùng (CV chính, không có thì mới nhất).
 */
export function homeMatchState(cvs: HomeCvRow[]): HomeMatchState {
  const ready = matchableCvs(cvs);
  if (ready.length) {
    return { kind: "ready", cvLabel: cvLabel(ready[0]), isPrimary: ready[0].is_primary, readyCount: ready.length };
  }
  if (cvs.length === 0) return { kind: "none" };
  if (cvs.some((c) => c.parse_status === "queued" || c.parse_status === "parsing")) return { kind: "reading" };
  return { kind: "failed" };
}
