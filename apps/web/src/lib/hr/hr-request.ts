// Helper thuần cho luồng đăng ký nhà tuyển dụng (S5-T02): map lỗi RPC, kiểm tra form, bộ lọc trang admin.
// Mã lỗi khớp db/migrations/0022_hr_onboarding_hardening.sql.

export type HrRequestStatus = "pending" | "approved" | "rejected";
export type HrStatusFilter = HrRequestStatus | "all";

export const HR_REQUEST_COLUMNS =
  "id, user_id, email, full_name, company_name, website, work_email, position, status, note, created_at, reviewed_at, reviewed_by";

export type HrRequestRow = {
  id: number;
  user_id: string;
  email: string | null;
  full_name: string | null;
  company_name: string;
  website: string | null;
  work_email: string | null;
  position: string | null;
  status: HrRequestStatus;
  note: string | null;
  created_at: string;
  reviewed_at: string | null;
  reviewed_by: string | null;
};

export const HR_STATUS_LABEL: Record<HrRequestStatus, string> = {
  pending: "Chờ duyệt",
  approved: "Đã duyệt",
  rejected: "Từ chối",
};

export const HR_STATUS_CLASS: Record<HrRequestStatus, string> = {
  pending: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  approved: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  rejected: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300",
};

export const HR_STATUS_FILTERS: { value: HrStatusFilter; label: string }[] = [
  { value: "pending", label: "Chờ duyệt" },
  { value: "approved", label: "Đã duyệt" },
  { value: "rejected", label: "Từ chối" },
  { value: "all", label: "Tất cả" },
];

/** Đọc ?trang-thai= của trang admin; giá trị lạ thì về mặc định "pending". */
export function parseHrStatusFilter(value: string | string[] | undefined): HrStatusFilter {
  const v = Array.isArray(value) ? value[0] : value;
  return HR_STATUS_FILTERS.some((f) => f.value === v) ? (v as HrStatusFilter) : "pending";
}

type RpcError = { code?: string | null; message?: string | null } | null | undefined;

/** Đổi lỗi Postgres/PostgREST của 2 RPC HR thành câu tiếng Việt cho người dùng. */
export function hrRequestErrorMessage(error: RpcError): string {
  const message = error?.message ?? "";
  if (message.includes("HR_ALREADY_HR")) return "Tài khoản này đã là nhà tuyển dụng.";
  if (message.includes("HR_REQUEST_PENDING")) {
    return "Bạn đã có một yêu cầu đang chờ duyệt. Vui lòng đợi admin xem xét.";
  }
  if (message.includes("HR_REQUEST_ALREADY_REVIEWED")) {
    return "Yêu cầu này đã được xử lý trước đó. Tải lại trang để xem kết quả mới nhất.";
  }
  switch (error?.code) {
    case "42501":
      return "Bạn không có quyền thực hiện thao tác này.";
    case "22023":
      return "Thiếu tên công ty hoặc email công việc.";
    case "P0002":
      return "Không tìm thấy yêu cầu.";
    default:
      return "Có lỗi xảy ra, hãy thử lại sau ít phút.";
  }
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export type HrFields = {
  companyName: string;
  website: string;
  workEmail: string;
  position: string;
};

/** Kiểm tra các trường công ty; trả về câu lỗi đầu tiên hoặc null nếu hợp lệ. */
export function validateHrFields(fields: HrFields): string | null {
  if (!fields.companyName) return "Vui lòng nhập tên công ty.";
  if (fields.companyName.length > 200) return "Tên công ty quá dài (tối đa 200 ký tự).";
  if (!fields.workEmail || !EMAIL_RE.test(fields.workEmail)) return "Email công việc không hợp lệ.";
  if (fields.website && !/^https?:\/\/\S+\.\S+$/i.test(fields.website)) {
    return "Website cần bắt đầu bằng http:// hoặc https://.";
  }
  if (fields.position.length > 100) return "Chức vụ quá dài (tối đa 100 ký tự).";
  return null;
}
