import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PageShell } from "@/components/home-cards";
import { HrJdForm } from "@/components/hr/hr-jd-form";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { requireAccess } from "@/lib/auth";
import type { TaxonomySkill } from "@/lib/cv-profile";
import {
  formFromJob,
  hrSaveJobErrorMessage,
  parseJobId,
  type HrJobDetail,
  type SaveJobAction,
} from "@/lib/hr/jd-parse";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Chỉnh sửa JD" };

type TaxonomyRow = { id: number; slug: string; name: string; aliases: string[] | null };

function parseSavedParam(raw: string | string[] | undefined): SaveJobAction | null {
  const v = Array.isArray(raw) ? raw[0] : raw;
  return v === "draft" || v === "publish" || v === "close" ? v : null;
}

export default async function EditHrJobPage({
  params,
  searchParams,
}: PageProps<"/hr/tin-tuyen-dung/[id]">) {
  const { id } = await params;
  const session = await requireAccess(`/hr/tin-tuyen-dung/${id}`);

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Chỉnh sửa JD">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Khi quản trị viên duyệt tài khoản nhà tuyển dụng, bạn sẽ xem và chỉnh sửa được JD của công ty mình.
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const jobId = parseJobId(id);
  if (jobId === null) notFound();

  const query = await searchParams;
  const justSaved = parseSavedParam(query["da-luu"]);

  const api = (await createClient()).schema("api");
  const [jobRes, taxRes] = await Promise.all([
    api.rpc("hr_get_job", { p_job_id: jobId }),
    api.from("v_skills").select("id, slug, name, aliases").order("name").returns<TaxonomyRow[]>(),
  ]);

  if (jobRes.error?.code === "P0002") notFound();

  if (jobRes.error || !jobRes.data) {
    const missing = jobRes.error?.code === "PGRST202";
    return (
      <PageShell title="Chỉnh sửa JD">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được JD</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0032 (api.hr_get_job). Báo nhóm chạy migration rồi tải lại trang."
              : hrSaveJobErrorMessage(jobRes.error)}
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const job = jobRes.data as HrJobDetail;
  const taxonomy: TaxonomySkill[] = (taxRes.data ?? []).map((r) => ({
    id: r.id,
    slug: r.slug,
    name: r.name,
    aliases: r.aliases ?? [],
  }));

  return (
    <PageShell title="Chỉnh sửa JD">
      <HrJdForm
        key={jobId}
        jobId={jobId}
        initialValues={formFromJob(job)}
        initialStatus={job.ui_status}
        taxonomy={taxonomy}
        justSavedAction={justSaved}
      />
    </PageShell>
  );
}
