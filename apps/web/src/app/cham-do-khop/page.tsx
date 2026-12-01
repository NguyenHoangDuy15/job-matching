import { UploadCloud } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { PageShell } from "@/components/home-cards";
import { JdForm, type PickJob } from "@/components/match-jd/jd-form";
import { JdHistory } from "@/components/match-jd/jd-history";
import type { CvOption } from "@/components/match/match-filters";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { requireAccess } from "@/lib/auth";
import { cvLabel } from "@/lib/cv-list";
import { WORK_MODE_LABEL, type WorkMode } from "@/lib/jobs/filters";
import { formatDay } from "@/lib/jobs/format";
import { matchableCvs, pickCv } from "@/lib/match";
import { parseSimulation } from "@/lib/match-errors";
import { MATCH_JD_PATH, parseJdParams } from "@/lib/match-jd";
import type { SingleHistoryRow } from "@/lib/match-single-saved";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Chấm độ khớp" };

// S5-H01 · US-20 · docs/ui/wireframe_match_jd.png (màn 1). Chỉ người tìm việc (proxy chặn vai trò khác).
// /cham-do-khop?tin=<public_id>&cv=<uuid>&cach=tin|van-ban|tep
// Dữ liệu: api.v_my_cvs, api.v_job_detail (tin trên URL), api.v_my_saved_jobs, api.v_my_match_history (gợi ý nhanh).
// S5-H02: báo cáo điểm hiện ngay dưới form (components/match-jd/jd-report.tsx).

const TITLE = "Chấm độ khớp CV với một tin tuyển dụng";

type CvRow = {
  id: string;
  mime: string;
  original_name: string | null;
  parse_status: string;
  is_primary: boolean;
  created_at: string;
  profile_confirmed_at: string | null;
};

type JobRow = {
  public_id: string;
  title: string;
  company_name: string | null;
  provinces: string[] | null;
  work_mode: WorkMode;
  valid_through: string | null;
};

type HistoryResults = { results: { public_id: string | null; title: string | null; company_name: string | null }[] };

/** "Công ty C · Hà Nội · Hybrid · hạn 12/12" */
function jobMeta(j: Pick<JobRow, "company_name" | "provinces" | "work_mode" | "valid_through">): string {
  return [
    j.company_name,
    j.provinces?.length ? j.provinces.join(", ") : null,
    j.work_mode && j.work_mode !== "unknown" ? WORK_MODE_LABEL[j.work_mode] : null,
    j.valid_through ? `hạn ${formatDay(j.valid_through)}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

export default async function MatchJdPage({ searchParams }: PageProps<"/cham-do-khop">) {
  await requireAccess(MATCH_JD_PATH);
  const query = await searchParams;
  const params = parseJdParams(query);
  const simulate = parseSimulation(query["gia-lap"]); // S5-H04: giả lập lỗi ở lần chấm đầu
  const api = (await createClient()).schema("api");

  const [cvs, job, saved, history, savedAll, singles] = await Promise.all([
    api
      .from("v_my_cvs")
      .select("id, mime, original_name, parse_status, is_primary, created_at, profile_confirmed_at")
      .returns<CvRow[]>(),
    params.jobId
      ? api
          .from("v_job_detail")
          .select("public_id, title, company_name, provinces, work_mode, valid_through")
          .eq("public_id", params.jobId)
          .maybeSingle<JobRow>()
      : Promise.resolve(null),
    api
      .from("v_my_saved_jobs")
      .select("public_id, title, company_name, valid_through")
      .eq("is_open", true)
      .order("saved_at", { ascending: false })
      .limit(8)
      .returns<Omit<JobRow, "provinces" | "work_mode">[]>(),
    api
      .from("v_my_match_history")
      .select("results")
      .order("created_at", { ascending: false })
      .limit(1)
      .returns<HistoryResults[]>(),
    // Mọi tin đã lưu (kể cả đã đóng) để nút Lưu trong báo cáo hiện đúng trạng thái (S5-H02).
    api.from("v_my_saved_jobs").select("public_id").returns<{ public_id: string }[]>(),
    // S5-H05: 10 lần chấm gần nhất (migration 0026). View chưa có / lỗi thì ẩn mục lịch sử.
    api
      .from("v_my_single_history")
      .select("id, cv_id, created_at, score_h, job_public_id, job_origin, job_title, company_name, job_is_open")
      .order("created_at", { ascending: false })
      .returns<SingleHistoryRow[]>(),
  ]);

  if (cvs.error) {
    return (
      <PageShell title={TITLE}>
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Chưa đọc được danh sách CV</AlertTitle>
          <AlertDescription>Hãy tải lại trang sau ít phút.</AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const all = cvs.data ?? [];
  const matchable = matchableCvs(all);
  const cv = pickCv(matchable, params.cvId);

  if (!cv) {
    const reading = all.some((c) => c.parse_status === "queued" || c.parse_status === "parsing");
    return (
      <PageShell title={TITLE}>
        <div className="grid max-w-3xl justify-items-center gap-3 rounded-lg border-2 border-dashed p-10 text-center">
          <UploadCloud className="size-8 text-muted-foreground" aria-hidden />
          <p className="font-medium">{reading ? "CV của bạn đang được đọc" : "Bạn cần tải CV để chấm độ khớp"}</p>
          <p className="max-w-md text-sm text-muted-foreground">
            {reading
              ? "Hãy đợi hệ thống đọc xong CV rồi quay lại trang này."
              : "Hệ thống so kỹ năng trong CV với yêu cầu của tin để chấm điểm và chỉ ra kỹ năng còn thiếu."}
          </p>
          <Link href={all.length ? "/ho-so" : "/ho-so/tai-cv"} className={buttonVariants()}>
            {all.length ? "Về Hồ sơ CV" : "Tải CV"}
          </Link>
        </div>
      </PageShell>
    );
  }

  const options: CvOption[] = matchable.map((c) => ({
    id: c.id,
    label: cvLabel(c),
    isPrimary: c.is_primary,
    confirmed: c.profile_confirmed_at != null,
  }));

  // Tin trên URL không còn mở (đã đóng / không tồn tại): báo và để người dùng chọn tin khác hoặc dán JD.
  const selected: PickJob | null = job?.data
    ? { publicId: job.data.public_id, title: job.data.title, meta: jobMeta(job.data) }
    : null;
  const missingJob = params.jobId != null && !selected;

  const savedPicks: PickJob[] = (saved.error ? [] : (saved.data ?? [])).map((s) => ({
    publicId: s.public_id,
    title: s.title,
    meta: jobMeta({ ...s, provinces: null, work_mode: "unknown" }),
  }));
  const recentPicks: PickJob[] = (history.error ? [] : (history.data?.[0]?.results ?? []))
    .filter((r): r is { public_id: string; title: string; company_name: string | null } => !!r.public_id && !!r.title)
    .slice(0, 8)
    .map((r) => ({ publicId: r.public_id, title: r.title, meta: r.company_name ?? "" }));

  return (
    <PageShell title={TITLE}>
      <JdForm
        key={`${params.jobId ?? ""}-${cv.id}-${params.tab}`}
        initialTab={missingJob ? "tin" : params.tab}
        initialJob={selected}
        missingJob={missingJob}
        cvs={options}
        initialCvId={cv.id}
        savedPicks={savedPicks}
        recentPicks={recentPicks}
        savedIds={savedAll.error ? [] : (savedAll.data ?? []).map((s) => s.public_id)}
        simulate={simulate}
      />
      <JdHistory
        rows={singles.error ? null : (singles.data ?? [])}
        cvLabels={Object.fromEntries(all.map((c) => [c.id, `${c.is_primary ? "★ " : ""}${cvLabel(c)}`]))}
      />
    </PageShell>
  );
}
