import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PageShell } from "@/components/home-cards";
import { HrCandidateRanking } from "@/components/hr/hr-candidate-ranking";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { requireAccess } from "@/lib/auth";
import type { BatchSummaryRow } from "@/lib/hr/batch-progress";
import type { RankedCandidateRow } from "@/lib/hr/hr-rank";
import { hrSaveJobErrorMessage, parseJobId, type HrJobDetail } from "@/lib/hr/jd-parse";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Xếp hạng ứng viên" };

export default async function HrJobCandidatesPage({
  params,
}: PageProps<"/hr/tin-tuyen-dung/[id]/ung-vien">) {
  const { id } = await params;
  const session = await requireAccess(`/hr/tin-tuyen-dung/${id}/ung-vien`);

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Xếp hạng ứng viên">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Khi quản trị viên duyệt tài khoản nhà tuyển dụng, bạn sẽ xem được bảng xếp hạng ứng viên của công ty.
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const jobId = parseJobId(id);
  if (jobId === null) notFound();

  const api = (await createClient()).schema("api");
  const [jobRes, rankedRes, batchesRes] = await Promise.all([
    api.rpc("hr_get_job", { p_job_id: jobId }),
    api
      .from("v_hr_ranked_candidates")
      .select(
        "request_id, ranked_at, engine_version, ranked_total, job_id, cv_id, rank, " +
          "display_name, target_title, years_exp, score_h, k, m, e, x, gap, explanation, " +
          "review_status, review_note, review_updated_at, cv_skill_slugs",
      )
      .eq("job_id", jobId)
      .order("rank", { ascending: true })
      .returns<RankedCandidateRow[]>(),
    api
      .from("v_hr_cv_batches")
      .select("batch_id, parsed_count, failed_count")
      .eq("job_id", jobId)
      .order("created_at", { ascending: false })
      .returns<Pick<BatchSummaryRow, "batch_id" | "parsed_count" | "failed_count">[]>(),
  ]);

  if (jobRes.error?.code === "P0002") notFound();

  if (jobRes.error || !jobRes.data) {
    return (
      <PageShell title="Xếp hạng ứng viên">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được thông tin JD</AlertTitle>
          <AlertDescription>{hrSaveJobErrorMessage(jobRes.error)}</AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  if (rankedRes.error) {
    const missing = rankedRes.error.code === "PGRST205" || rankedRes.error.code === "42703";
    return (
      <PageShell title="Xếp hạng ứng viên">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được danh sách xếp hạng</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0036 (api.v_hr_ranked_candidates). Báo nhóm chạy migration rồi tải lại trang."
              : "Hãy tải lại trang sau ít giây."}
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const job = jobRes.data as HrJobDetail;
  const requiredSkills = (job.skills ?? [])
    .filter((s) => s.level === "required")
    .map((s) => ({ slug: s.slug, name: s.name }));
  const batches = batchesRes.error ? [] : (batchesRes.data ?? []);
  const parsedCount = batches.reduce((acc, b) => acc + (b.parsed_count ?? 0), 0);
  const failedCount = batches.reduce((acc, b) => acc + (b.failed_count ?? 0), 0);
  const latestBatchId = batches[0]?.batch_id ?? null;

  return (
    <PageShell title="Xếp hạng ứng viên">
      <HrCandidateRanking
        jobId={jobId}
        jobTitle={job.title}
        requiredSkills={requiredSkills}
        initialCandidates={rankedRes.data ?? []}
        parsedCount={parsedCount}
        failedCount={failedCount}
        latestBatchId={latestBatchId}
      />
    </PageShell>
  );
}
