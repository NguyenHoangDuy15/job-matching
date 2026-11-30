// Danh sách JD của công ty cho trang /hr/tin-tuyen-dung (S5-T04, US-23). Hàm thuần, chạy được cả server lẫn `node --test`.
// Nguồn: api.v_hr_my_jobs (migration 0024). RLS của core.jobs tự giới hạn theo org của HR.

export type JobUiStatus = "draft" | "open" | "closed";
export type MyJobsFilter = "all" | JobUiStatus;

export type HrJobRow = {
  id: number | string;
  public_id: string;
  org_id: number | string | null;
  owner_user_id: string | null;
  title: string;
  status: string;
  is_draft: boolean;
  ui_status: JobUiStatus;
  posted_at: string | null;
  valid_through: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
};

export const MY_JOBS_COLUMNS =
  "id, public_id, org_id, owner_user_id, title, status, is_draft, ui_status, " +
  "posted_at, valid_through, closed_at, created_at, updated_at";

/** Thứ tự tab trên trang. */
export const MY_JOBS_FILTERS: readonly MyJobsFilter[] = ["all", "draft", "open", "closed"];

export const MY_JOBS_FILTER_LABEL: Record<MyJobsFilter, string> = {
  all: "Tất cả",
  draft: "Nháp",
  open: "Đang tuyển",
  closed: "Đã đóng",
};

export const JOB_STATUS_LABEL: Record<JobUiStatus, string> = {
  draft: "Nháp",
  open: "Đang tuyển",
  closed: "Đã đóng",
};

/** Màu nhãn trạng thái: xám = nháp, xanh = đang tuyển, đỏ nhạt = đã đóng. */
export const JOB_STATUS_CLASS: Record<JobUiStatus, string> = {
  draft: "bg-muted text-muted-foreground",
  open: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
  closed: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200",
};

/** Giá trị `?trang-thai=` → bộ lọc; thiếu hoặc lạ → "all". */
export function parseMyJobsFilter(value: string | string[] | undefined): MyJobsFilter {
  const v = Array.isArray(value) ? value[0] : value;
  return v === "draft" || v === "open" || v === "closed" ? v : "all";
}

/** Đếm số JD theo từng tab; "all" là tổng. Dòng có ui_status lạ chỉ tính vào tổng. */
export function countByUiStatus(rows: ReadonlyArray<Pick<HrJobRow, "ui_status">>): Record<MyJobsFilter, number> {
  const counts: Record<MyJobsFilter, number> = { all: 0, draft: 0, open: 0, closed: 0 };
  for (const row of rows) {
    counts.all += 1;
    if (row.ui_status in JOB_STATUS_LABEL) counts[row.ui_status] += 1;
  }
  return counts;
}

/** Dòng thuộc tab đang chọn. */
export function filterJobs<T extends Pick<HrJobRow, "ui_status">>(rows: readonly T[], filter: MyJobsFilter): T[] {
  return filter === "all" ? [...rows] : rows.filter((r) => r.ui_status === filter);
}

/** Link tab: "all" bỏ tham số để URL gọn. */
export function myJobsHref(filter: MyJobsFilter): string {
  return filter === "all" ? "/hr/tin-tuyen-dung" : `/hr/tin-tuyen-dung?trang-thai=${filter}`;
}
