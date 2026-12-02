import type { Metadata } from "next";
import Link from "next/link";
import { PageShell } from "@/components/home-cards";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { formatDateTimeVN } from "@/lib/admin/crawl-runs";
import { requireAccess } from "@/lib/auth";
import {
  countByUiStatus,
  filterJobs,
  type HrJobRow,
  JOB_STATUS_CLASS,
  JOB_STATUS_LABEL,
  MY_JOBS_COLUMNS,
  MY_JOBS_FILTER_LABEL,
  MY_JOBS_FILTERS,
  type MyJobsFilter,
  myJobsHref,
  parseMyJobsFilter,
} from "@/lib/hr/my-jobs";
import { createClient } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Tin tuyển dụng" };

const EMPTY_TEXT: Record<MyJobsFilter, string> = {
  all: "Công ty bạn chưa có JD nào.",
  draft: "Không có JD nháp.",
  open: "Không có JD đang tuyển.",
  closed: "Chưa có JD nào đã đóng.",
};

export default async function HrJobsPage({ searchParams }: PageProps<"/hr/tin-tuyen-dung">) {
  const session = await requireAccess("/hr/tin-tuyen-dung");

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Tin tuyển dụng">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Khi quản trị viên duyệt tài khoản nhà tuyển dụng, danh sách JD của công ty sẽ hiện ở đây.
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const params = await searchParams;
  const filter = parseMyJobsFilter(params["trang-thai"]);

  const api = (await createClient()).schema("api");
  const { data, error } = await api
    .from("v_hr_my_jobs")
    .select(MY_JOBS_COLUMNS)
    .order("updated_at", { ascending: false })
    .returns<HrJobRow[]>();

  const missing = error?.code === "42703" || error?.code === "PGRST204" || error?.code === "PGRST205";
  const all = data ?? [];
  const counts = countByUiStatus(all);
  const jobs = filterJobs(all, filter);

  return (
    <PageShell title="Tin tuyển dụng">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          JD của công ty bạn, mới cập nhật lên trước. Giờ Việt Nam.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <Link href="/hr" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Về tổng quan
          </Link>
          <Link href="/hr/tin-tuyen-dung/moi" className={buttonVariants({ size: "sm" })}>
            Tạo JD mới
          </Link>
        </div>
      </div>

      <nav aria-label="Lọc theo trạng thái" className="flex flex-wrap gap-2">
        {MY_JOBS_FILTERS.map((f) => {
          const active = f === filter;
          return (
            <Link
              key={f}
              href={myJobsHref(f)}
              aria-current={active ? "page" : undefined}
              className={buttonVariants({ variant: active ? "default" : "outline", size: "sm" })}
            >
              {MY_JOBS_FILTER_LABEL[f]}
              <span className="ml-1 tabular-nums opacity-70">({counts[f]})</span>
            </Link>
          );
        })}
      </nav>

      {error ? (
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được danh sách JD</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0024 (api.v_hr_my_jobs). Báo nhóm chạy migration rồi tải lại trang."
              : "Hãy tải lại trang sau ít phút."}
          </AlertDescription>
        </Alert>
      ) : jobs.length === 0 ? (
        <div className="grid justify-items-center gap-3 rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
          <p>{EMPTY_TEXT[filter]}</p>
          {(filter === "all" || filter === "draft") && (
            <Link href="/hr/tin-tuyen-dung/moi" className={buttonVariants({ size: "sm" })}>
              Tạo JD đầu tiên
            </Link>
          )}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Tiêu đề</th>
                <th className="px-3 py-2 font-medium">Trạng thái</th>
                <th className="px-3 py-2 font-medium">Ngày đăng</th>
                <th className="px-3 py-2 font-medium">Hạn nộp</th>
                <th className="px-3 py-2 font-medium">Cập nhật</th>
                <th className="px-3 py-2 text-right font-medium">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => (
                <tr key={job.id} className="border-t">
                  <td className="px-3 py-2 font-medium">
                    <Link href={`/hr/tin-tuyen-dung/${job.id}`} className="hover:underline">
                      {job.title}
                    </Link>
                  </td>
                  <td className="px-3 py-2">
                    <span
                      className={cn(
                        "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                        JOB_STATUS_CLASS[job.ui_status],
                      )}
                    >
                      {JOB_STATUS_LABEL[job.ui_status] ?? job.ui_status}
                    </span>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{formatDateTimeVN(job.posted_at)}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{formatDateTimeVN(job.valid_through)}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{formatDateTimeVN(job.updated_at)}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-1">
                      <Link
                        href={`/hr/tin-tuyen-dung/${job.id}/ung-vien`}
                        className={buttonVariants({ variant: "outline", size: "xs" })}
                      >
                        Ứng viên
                      </Link>
                      <Link
                        href={`/hr/tin-tuyen-dung/${job.id}/tai-cv`}
                        className={buttonVariants({ variant: "outline", size: "xs" })}
                      >
                        Tải lô CV
                      </Link>
                      <Link
                        href={`/hr/tin-tuyen-dung/${job.id}`}
                        className={buttonVariants({ variant: "ghost", size: "xs" })}
                      >
                        Chỉnh sửa
                      </Link>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </PageShell>
  );
}
