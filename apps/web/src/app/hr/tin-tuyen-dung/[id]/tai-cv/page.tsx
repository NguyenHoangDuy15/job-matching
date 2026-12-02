import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PageShell } from "@/components/home-cards";
import { HrBatchUpload } from "@/components/hr/hr-batch-upload";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { formatDateTimeVN } from "@/lib/admin/crawl-runs";
import { requireAccess } from "@/lib/auth";
import {
  BATCH_STATUS_CLASS,
  BATCH_STATUS_LABEL,
  type BatchSummaryRow,
} from "@/lib/hr/batch-progress";
import { hrSaveJobErrorMessage, parseJobId, type HrJobDetail } from "@/lib/hr/jd-parse";
import { createClient } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Tải lô CV ứng viên" };

type TermsRow = { version: string; summary: string | null };

export default async function HrBatchUploadPage({
  params,
}: PageProps<"/hr/tin-tuyen-dung/[id]/tai-cv">) {
  const { id } = await params;
  const session = await requireAccess(`/hr/tin-tuyen-dung/${id}/tai-cv`);

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Tải lô CV ứng viên">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Khi quản trị viên duyệt tài khoản nhà tuyển dụng, bạn sẽ có thể tải lô CV ứng viên cho các JD của công ty.
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const jobId = parseJobId(id);
  if (jobId === null) notFound();

  const api = (await createClient()).schema("api");
  const [jobRes, termsRes, batchesRes] = await Promise.all([
    api.rpc("hr_get_job", { p_job_id: jobId }),
    api.from("v_cv_terms_current").select("version, summary").maybeSingle<TermsRow>(),
    api
      .from("v_hr_cv_batches")
      .select(
        "batch_id, job_id, job_title, file_count, status, created_at, completed_at, " +
          "total_registered, queued_count, parsing_count, parsed_count, failed_count",
      )
      .eq("job_id", jobId)
      .order("created_at", { ascending: false })
      .limit(10)
      .returns<BatchSummaryRow[]>(),
  ]);

  if (jobRes.error?.code === "P0002") notFound();

  if (jobRes.error || !jobRes.data) {
    return (
      <PageShell title="Tải lô CV ứng viên">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được thông tin JD</AlertTitle>
          <AlertDescription>{hrSaveJobErrorMessage(jobRes.error)}</AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const job = jobRes.data as HrJobDetail;
  const termsVersion = termsRes.data?.version ?? "cv-2026-11";
  const termsSummary = termsRes.data?.summary ?? null;
  const recentBatches = batchesRes.error ? [] : (batchesRes.data ?? []);

  return (
    <PageShell title="Tải lô CV ứng viên">
      <HrBatchUpload
        jobId={jobId}
        jobTitle={job.title}
        jobStatus={job.ui_status}
        termsVersion={termsVersion}
        termsSummary={termsSummary}
      />

      {recentBatches.length > 0 && (
        <section aria-label="Các lô CV đã tải gần đây" className="grid gap-3 border-t pt-6">
          <h2 className="text-base font-semibold">Lô CV đã tải gần đây</h2>
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full min-w-[640px] text-sm">
              <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">Thời điểm tạo</th>
                  <th className="px-3 py-2 font-medium">Trạng thái</th>
                  <th className="px-3 py-2 font-medium">Tiến độ</th>
                  <th className="px-3 py-2 text-right font-medium">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {recentBatches.map((b) => (
                  <tr key={b.batch_id} className="border-t">
                    <td className="px-3 py-2 whitespace-nowrap">{formatDateTimeVN(b.created_at)}</td>
                    <td className="px-3 py-2">
                      <span
                        className={cn(
                          "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                          BATCH_STATUS_CLASS[b.status],
                        )}
                      >
                        {BATCH_STATUS_LABEL[b.status] ?? b.status}
                      </span>
                    </td>
                    <td className="px-3 py-2 tabular-nums text-xs text-muted-foreground">
                      {b.parsed_count} thành công · {b.failed_count} lỗi · {b.queued_count + b.parsing_count} đang xử lý /{" "}
                      {b.total_registered} tệp
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <Link
                        href={`/hr/tin-tuyen-dung/${jobId}/lo-cv/${b.batch_id}`}
                        className={buttonVariants({ variant: "outline", size: "xs" })}
                      >
                        Xem tiến độ
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </PageShell>
  );
}
