import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PageShell } from "@/components/home-cards";
import { HrBatchUpload } from "@/components/hr/hr-batch-upload";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { requireAccess } from "@/lib/auth";
import { hrSaveJobErrorMessage, parseJobId, type HrJobDetail } from "@/lib/hr/jd-parse";
import { createClient } from "@/lib/supabase/server";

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
  const [jobRes, termsRes] = await Promise.all([
    api.rpc("hr_get_job", { p_job_id: jobId }),
    api.from("v_cv_terms_current").select("version, summary").maybeSingle<TermsRow>(),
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

  return (
    <PageShell title="Tải lô CV ứng viên">
      <HrBatchUpload
        jobId={jobId}
        jobTitle={job.title}
        jobStatus={job.ui_status}
        termsVersion={termsVersion}
        termsSummary={termsSummary}
      />
    </PageShell>
  );
}
