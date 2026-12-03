// Helper thuần cho trang quản trị người dùng /admin/nguoi-dung (S7-T01, US-31).
import type { AccountStatus, Role } from "../auth-rules.ts";

export const ADMIN_USER_COLUMNS =
  "user_id, email, full_name, role, status, org_id, org_name, locked_reason, last_sign_in_at, created_at, updated_at";

export const ADMIN_ORG_COLUMNS = "id, name, email_domain, created_at";

export const ADMIN_USERS_DEFAULT_LIMIT = 20;
export const ADMIN_USERS_MAX_LIMIT = 100;
export const MAX_LOCK_REASON = 500;

export type AdminUserRow = {
  user_id: string;
  email: string | null;
  full_name: string | null;
  role: Role;
  status: AccountStatus;
  org_id: string | null;
  org_name: string | null;
  locked_reason: string | null;
  last_sign_in_at: string | null;
  created_at: string;
  updated_at: string;
};

export type AdminOrgOption = {
  id: string;
  name: string;
  email_domain: string | null;
  created_at: string;
};

export type RoleFilter = Role | "all";
export type StatusFilter = AccountStatus | "all";

export type AdminUsersQuery = {
  q: string;
  role: RoleFilter;
  status: StatusFilter;
  page: number;
  pageSize: number;
};

export const ROLE_FILTERS: readonly { value: RoleFilter; label: string }[] = [
  { value: "all", label: "Mọi vai trò" },
  { value: "seeker", label: "Người tìm việc" },
  { value: "hr", label: "Nhà tuyển dụng" },
  { value: "admin", label: "Quản trị viên" },
];

export const STATUS_FILTERS: readonly { value: StatusFilter; label: string }[] = [
  { value: "all", label: "Mọi trạng thái" },
  { value: "active", label: "Hoạt động" },
  { value: "pending_hr", label: "Chờ duyệt HR" },
  { value: "locked", label: "Bị khóa" },
];

export const ACCOUNT_STATUS_LABEL: Record<AccountStatus, string> = {
  active: "Hoạt động",
  pending_hr: "Chờ duyệt HR",
  locked: "Bị khóa",
};

export const ACCOUNT_STATUS_CLASS: Record<AccountStatus, string> = {
  active: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
  pending_hr: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
  locked: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200",
};

export const ROLE_BADGE_CLASS: Record<Role, string> = {
  seeker: "bg-muted text-foreground",
  hr: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
  admin: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-200",
};

function firstParam(raw: string | string[] | undefined): string {
  if (typeof raw === "string") return raw;
  if (Array.isArray(raw) && typeof raw[0] === "string") return raw[0];
  return "";
}

export function isValidRole(v: unknown): v is Role {
  return v === "seeker" || v === "hr" || v === "admin";
}

export function isValidStatus(v: unknown): v is AccountStatus {
  return v === "active" || v === "pending_hr" || v === "locked";
}

/** Chuẩn hóa tham số tìm kiếm & phân trang từ URL /admin/nguoi-dung. */
export function parseAdminUsersParams(
  params: Record<string, string | string[] | undefined>,
): AdminUsersQuery {
  const rawQ = firstParam(params.q).trim().toLowerCase().slice(0, 120);
  const rawRole = firstParam(params["vai-tro"]);
  const rawStatus = firstParam(params["trang-thai"]);
  const rawPage = Number.parseInt(firstParam(params.trang), 10);
  const rawLimit = Number.parseInt(firstParam(params["gioi-han"]), 10);

  const page = Number.isFinite(rawPage) && rawPage >= 1 ? rawPage : 1;
  const pageSize =
    Number.isFinite(rawLimit) && rawLimit >= 1
      ? Math.min(rawLimit, ADMIN_USERS_MAX_LIMIT)
      : ADMIN_USERS_DEFAULT_LIMIT;

  return {
    q: rawQ,
    role: isValidRole(rawRole) ? rawRole : "all",
    status: isValidStatus(rawStatus) ? rawStatus : "all",
    page,
    pageSize,
  };
}

/** Escape ký tự đại diện LIKE/ILIKE (% _ \) để tìm email chính xác theo chuỗi con. */
export function escapeIlikePattern(raw: string): string {
  return raw.replace(/[\\%_]/g, (ch) => `\\${ch}`);
}

export function paginationRange(page: number, pageSize: number): { from: number; to: number } {
  const safePage = Math.max(1, Math.floor(page));
  const safeSize = Math.max(1, Math.min(ADMIN_USERS_MAX_LIMIT, Math.floor(pageSize)));
  const from = (safePage - 1) * safeSize;
  return { from, to: from + safeSize - 1 };
}

export function totalPages(totalCount: number, pageSize: number): number {
  if (totalCount <= 0) return 1;
  return Math.max(1, Math.ceil(totalCount / Math.max(1, pageSize)));
}

export function buildAdminUsersHref(next: Partial<AdminUsersQuery>): string {
  const sp = new URLSearchParams();
  const q = (next.q ?? "").trim().toLowerCase();
  if (q) sp.set("q", q);
  if (next.role && next.role !== "all") sp.set("vai-tro", next.role);
  if (next.status && next.status !== "all") sp.set("trang-thai", next.status);
  if (next.page && next.page > 1) sp.set("trang", String(next.page));
  if (next.pageSize && next.pageSize !== ADMIN_USERS_DEFAULT_LIMIT) {
    sp.set("gioi-han", String(Math.min(next.pageSize, ADMIN_USERS_MAX_LIMIT)));
  }
  const qs = sp.toString();
  return qs ? `/admin/nguoi-dung?${qs}` : "/admin/nguoi-dung";
}

export function validateLockReason(
  raw: string | null | undefined,
): { ok: true; value: string } | { ok: false; error: string } {
  const cleaned = (raw ?? "")
    .replace(/\r\n?/g, "\n")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .trim();
  if (!cleaned) {
    return { ok: false, error: "Vui lòng nhập lý do khóa tài khoản." };
  }
  if (cleaned.length > MAX_LOCK_REASON) {
    return { ok: false, error: `Lý do khóa quá dài (tối đa ${MAX_LOCK_REASON} ký tự).` };
  }
  return { ok: true, value: cleaned };
}

/** Dịch mã lỗi RPC api.admin_set_role / api.admin_set_account_status (migration 0044). */
export function adminUserErrorMessage(
  err: { code?: string | null; message?: string | null } | null | undefined,
): string {
  const code = err?.code ?? "";
  const msg = (err?.message ?? "").toLowerCase();

  if (code === "42501") return "Bạn không có quyền quản trị để thực hiện thao tác này.";
  if (code === "P0002") return "Không tìm thấy tài khoản người dùng.";
  if (code === "PGRST202" || code === "PGRST205") {
    return "Database chưa có migration 0044 (quản trị người dùng). Báo nhóm chạy migration rồi thử lại.";
  }
  if (code === "22023") {
    if (msg.includes("hr role requires organization")) {
      return "Khi chuyển sang Nhà tuyển dụng (HR), bắt buộc phải chọn công ty hợp lệ.";
    }
    if (msg.includes("organization not found")) {
      return "Công ty đã chọn không tồn tại.";
    }
    if (msg.includes("last active admin")) {
      return "Không thể hạ vai trò hoặc khóa quản trị viên đang hoạt động cuối cùng.";
    }
    if (msg.includes("own account")) {
      return "Bạn không thể tự khóa tài khoản của chính mình.";
    }
    if (msg.includes("lock reason is required")) {
      return "Vui lòng nhập lý do khi khóa tài khoản.";
    }
    if (msg.includes("reason too long")) {
      return `Lý do khóa quá dài (tối đa ${MAX_LOCK_REASON} ký tự).`;
    }
    return "Dữ liệu cập nhật không hợp lệ.";
  }
  return "Chưa thể cập nhật tài khoản, hãy thử lại.";
}
