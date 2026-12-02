import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PageShell } from "@/components/home-cards";
import { HrBatchProgress } from "@/components/hr/hr-batch-progress";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { requireAccess } from "@/lib/auth";
import { isUuid } from "@/lib/cv";
import { rowsToBatchSnapshot, type BatchProgressRow } from "@/lib/hr/batch-progress";
import { hrSaveJobErrorMessage, parseJobId, type HrJobDetail } from "@/lib/hr/jd-parse";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Tiến độ xử lý lô CV" };

export default async function HrBatchProgressPage({
  params,
}: PageProps<"/hr/tin-tuyen-dung/[id]/lo-cv/[batchId]">) {
  const { id, batchId } = await params;
  const session = await requireAccess(`/hr/tin-tuyen-dung/${id}/lo-cv/${batchId}`);

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Tiến độ xử lý lô CV">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Khi quản trị viên duyệt tài khoản nhà tuyển dụng, bạn sẽ theo dõi được tiến độ các lô CV của công ty.
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const jobId = parseJobId(id);
  if (jobId === null || !isUuid(batchId)) notFound();

  const api = (await createClient()).schema("api");
  const [jobRes, batchRes] = await Promise.all([
    api.rpc("hr_get_job", { p_job_id: jobId }),
    api
      .from("v_hr_cv_batch_progress")
      .select(
        "batch_id, job_id, batch_file_count, batch_status, batch_created_at, batch_completed_at, " +
          "cv_id, display_name, size_bytes, parse_status, parse_error, created_at, parse_started_at",
      )
      .eq("batch_id", batchId)
      .eq("job_id", jobId)
      .returns<BatchProgressRow[]>(),
  ]);

  if (jobRes.error?.code === "P0002") notFound();

  if (jobRes.error || !jobRes.data) {
    return (
      <PageShell title="Tiến độ xử lý lô CV">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được thông tin JD</AlertTitle>
          <AlertDescription>{hrSaveJobErrorMessage(jobRes.error)}</AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  if (batchRes.error) {
    const missing = batchRes.error.code === "PGRST205" || batchRes.error.code === "42703";
    return (
      <PageShell title="Tiến độ xử lý lô CV">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được tiến độ lô CV</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0035 (api.v_hr_cv_batch_progress). Báo nhóm chạy migration rồi tải lại trang."
              : "Hãy tải lại trang sau ít giây."}
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const snap = rowsToBatchSnapshot(batchRes.data ?? []);
  if (!snap) notFound();

  const job = jobRes.data as HrJobDetail;

  return (
    <PageShell title="Tiến độ xử lý lô CV">
      <HrBatchProgress
        jobId={jobId}
        jobTitle={job.title}
        initialMeta={snap.meta}
        initialItems={snap.items}
      />
    </PageShell>
  );
}
