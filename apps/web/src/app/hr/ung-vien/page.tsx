import type { Metadata } from "next";
import Link from "next/link";
import { PageShell } from "@/components/home-cards";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { requireAccess } from "@/lib/auth";
import {
  JOB_STATUS_CLASS,
  JOB_STATUS_LABEL,
  MY_JOBS_COLUMNS,
  type HrJobRow,
} from "@/lib/hr/my-jobs";
import { createClient } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Ứng viên" };

export default async function HrCandidatesHubPage() {
  const session = await requireAccess("/hr/ung-vien");

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Ứng viên">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Khi quản trị viên duyệt tài khoản nhà tuyển dụng, bạn sẽ xem và xếp hạng ứng viên theo từng JD tại đây.
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const api = (await createClient()).schema("api");
  const { data, error } = await api
    .from("v_hr_my_jobs")
    .select(MY_JOBS_COLUMNS)
    .order("updated_at", { ascending: false })
    .returns<HrJobRow[]>();

  const jobs = data ?? [];

  return (
    <PageShell title="Ứng viên theo tin tuyển dụng">
      <p className="text-sm text-muted-foreground">
        Chọn một JD của công ty bạn để tải lô CV hoặc xem bảng xếp hạng ứng viên.
      </p>

      {error ? (
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được danh sách JD</AlertTitle>
          <AlertDescription>Hãy tải lại trang sau ít phút.</AlertDescription>
        </Alert>
      ) : jobs.length === 0 ? (
        <div className="grid justify-items-center gap-3 rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
          <p>Công ty bạn chưa có JD nào.</p>
          <Link href="/hr/tin-tuyen-dung/moi" className={buttonVariants({ size: "sm" })}>
            Tạo JD mới
          </Link>
        </div>
      ) : (
        <ul className="grid divide-y rounded-lg border text-sm">
          {jobs.map((job) => (
            <li key={job.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <Link href={`/hr/tin-tuyen-dung/${job.id}/ung-vien`} className="font-medium hover:underline">
                  {job.title}
                </Link>
                <span
                  className={cn(
                    "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                    JOB_STATUS_CLASS[job.ui_status],
                  )}
                >
                  {JOB_STATUS_LABEL[job.ui_status] ?? job.ui_status}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <Link
                  href={`/hr/tin-tuyen-dung/${job.id}/tai-cv`}
                  className={buttonVariants({ variant: "outline", size: "xs" })}
                >
                  Tải lô CV
                </Link>
                <Link
                  href={`/hr/tin-tuyen-dung/${job.id}/ung-vien`}
                  className={buttonVariants({ size: "xs" })}
                >
                  Xem xếp hạng
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
    </PageShell>
  );
}
