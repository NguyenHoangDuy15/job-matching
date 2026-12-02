// Trang Hướng dẫn (S8-H01 · US-34): chọn phần hướng dẫn theo vai trò. Import có đuôi .ts để `node --test` chạy được.
import type { Role } from "./auth-rules.ts";

export type GuideRole = "nguoi-tim-viec" | "nha-tuyen-dung" | "quan-tri";

export const GUIDE_PATH = "/huong-dan";

export const GUIDE_ROLES: { id: GuideRole; label: string }[] = [
  { id: "nguoi-tim-viec", label: "Người tìm việc" },
  { id: "nha-tuyen-dung", label: "Nhà tuyển dụng" },
  { id: "quan-tri", label: "Quản trị viên" },
];

const FROM_ROLE: Record<Role, GuideRole> = { seeker: "nguoi-tim-viec", hr: "nha-tuyen-dung", admin: "quan-tri" };

/**
 * ?vai-tro= trên URL nếu hợp lệ; không thì theo vai trò đang đăng nhập (khách xem phần người tìm việc).
 * Người tìm việc đang chờ duyệt nhà tuyển dụng thì mở sẵn phần nhà tuyển dụng.
 */
export function guideRole(raw: string | string[] | undefined, session: { role: Role; status?: string } | null): GuideRole {
  const v = Array.isArray(raw) ? raw[0] : raw;
  if (GUIDE_ROLES.some((r) => r.id === v)) return v as GuideRole;
  if (!session) return "nguoi-tim-viec";
  if (session.role === "seeker" && session.status === "pending_hr") return "nha-tuyen-dung";
  return FROM_ROLE[session.role];
}

/** Link tab: vai trò mặc định của người xem thì không ghi lên URL. */
export function guideHref(role: GuideRole, fallback: GuideRole): string {
  return role === fallback ? `${GUIDE_PATH}#vai-tro` : `${GUIDE_PATH}?vai-tro=${role}#vai-tro`;
}
