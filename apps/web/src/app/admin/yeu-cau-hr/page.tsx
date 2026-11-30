import type { Metadata } from "next";
import Link from "next/link";
import { PageShell } from "@/components/home-cards";
import { HrReviewForm } from "@/components/hr/hr-forms";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { formatDateTimeVN } from "@/lib/admin/crawl-runs";
import { requireAccess } from "@/lib/auth";
import {
  HR_REQUEST_COLUMNS,
  HR_STATUS_CLASS,
  HR_STATUS_FILTERS,
  HR_STATUS_LABEL,
  parseHrStatusFilter,
  type HrRequestRow,
} from "@/lib/hr/hr-request";
import { createClient } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Yêu cầu HR" };

const LIMIT = 200;

export default async function HrRequestsPage({ searchParams }: PageProps<"/admin/yeu-cau-hr">) {
  await requireAccess("/admin/yeu-cau-hr");
  const params = await searchParams;
  const filter = parseHrStatusFilter(params["trang-thai"]);

  const api = (await createClient()).schema("api");
  let query = api.from("v_admin_hr_requests").select(HR_REQUEST_COLUMNS);
  if (filter !== "all") query = query.eq("status", filter);
  const { data, error } = await query
    .order("created_at", { ascending: false })
    .limit(LIMIT)
    .returns<HrRequestRow[]>();

  const missing = error?.code === "42703" || error?.code === "PGRST204" || error?.code === "PGRST205";
  const rows = data ?? [];

  return (
    <PageShell title="Yêu cầu tài khoản nhà tuyển dụng">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <nav className="flex flex-wrap gap-2" aria-label="Lọc theo trạng thái">
          {HR_STATUS_FILTERS.map((item) => (
            <Link
              key={item.value}
              href={`/admin/yeu-cau-hr?trang-thai=${item.value}`}
              aria-current={item.value === filter ? "page" : undefined}
              className={buttonVariants({ variant: item.value === filter ? "default" : "outline", size: "sm" })}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <Link href="/admin" className={buttonVariants({ variant: "outline", size: "sm" })}>
          Về tổng quan
        </Link>
      </div>

      {error ? (
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được danh sách yêu cầu</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0022 (api.v_admin_hr_requests). Báo nhóm chạy migration rồi tải lại trang."
              : "Hãy tải lại trang sau ít phút."}
          </AlertDescription>
        </Alert>
      ) : rows.length === 0 ? (
        <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
          {filter === "pending" ? "Không có yêu cầu nào đang chờ duyệt." : "Không có yêu cầu nào."}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full min-w-[1000px] text-sm">
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Công ty</th>
                <th className="px-3 py-2 font-medium">Người gửi</th>
                <th className="px-3 py-2 font-medium">Email công việc</th>
                <th className="px-3 py-2 font-medium">Chức vụ</th>
                <th className="px-3 py-2 font-medium">Trạng thái</th>
                <th className="px-3 py-2 font-medium">Gửi lúc</th>
                <th className="px-3 py-2 font-medium">Xử lý</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="border-t align-top">
                  <td className="px-3 py-2">
                    <div className="font-medium">{row.company_name}</div>
                    {row.website && (
                      <a
                        href={row.website}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="break-all text-xs text-muted-foreground underline underline-offset-4"
                      >
                        {row.website}
                      </a>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <div>{row.full_name ?? "—"}</div>
                    <div className="break-all text-xs text-muted-foreground">{row.email ?? "—"}</div>
                  </td>
                  <td className="break-all px-3 py-2">{row.work_email ?? "—"}</td>
                  <td className="px-3 py-2">{row.position ?? "—"}</td>
                  <td className="px-3 py-2">
                    <span
                      className={cn(
                        "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                        HR_STATUS_CLASS[row.status],
                      )}
                    >
                      {HR_STATUS_LABEL[row.status]}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">{formatDateTimeVN(row.created_at)}</td>
                  <td className="w-72 px-3 py-2">
                    {row.status === "pending" ? (
                      <HrReviewForm requestId={row.id} />
                    ) : (
                      <div className="grid gap-1 text-xs text-muted-foreground">
                        {row.reviewed_at && <span>Xử lý lúc {formatDateTimeVN(row.reviewed_at)}</span>}
                        {row.note && <span className="whitespace-pre-wrap text-foreground">{row.note}</span>}
                      </div>
                    )}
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
