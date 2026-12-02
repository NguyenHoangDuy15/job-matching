import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PageShell } from "@/components/home-cards";
import { HrCandidateDetail } from "@/components/hr/hr-candidate-detail";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { requireAccess } from "@/lib/auth";
import { isUuid } from "@/lib/cv";
import type { CandidateDetailPayload } from "@/lib/hr/candidate-detail";
import { hrSaveJobErrorMessage, parseJobId } from "@/lib/hr/jd-parse";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Chi tiết ứng viên" };

export default async function HrCandidateDetailPage({
  params,
}: PageProps<"/hr/tin-tuyen-dung/[id]/ung-vien/[cvId]">) {
  const { id, cvId } = await params;
  const session = await requireAccess(`/hr/tin-tuyen-dung/${id}/ung-vien/${cvId}`);

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Chi tiết ứng viên">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Khi quản trị viên duyệt tài khoản nhà tuyển dụng, bạn sẽ xem được chi tiết và CV gốc của ứng viên.
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const jobId = parseJobId(id);
  if (jobId === null || !isUuid(cvId)) notFound();

  const api = (await createClient()).schema("api");
  const { data, error } = await api.rpc("hr_get_candidate_detail", {
    p_job_id: jobId,
    p_cv_id: cvId,
  });

  if (error?.code === "P0002") notFound();

  if (error || !data) {
    const missing = error?.code === "PGRST202";
    return (
      <PageShell title="Chi tiết ứng viên">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được chi tiết ứng viên</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0037 (api.hr_get_candidate_detail). Báo nhóm chạy migration rồi tải lại trang."
              : hrSaveJobErrorMessage(error)}
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const payload = data as CandidateDetailPayload;
  // Không gửi storage_path nội bộ xuống trình duyệt
  const { storage_path: _hiddenPath, ...safeCandidate } = payload.candidate;
  void _hiddenPath;

  return (
    <PageShell title="Chi tiết ứng viên">
      <HrCandidateDetail
        detail={{
          ...payload,
          candidate: safeCandidate,
        }}
      />
    </PageShell>
  );
}
