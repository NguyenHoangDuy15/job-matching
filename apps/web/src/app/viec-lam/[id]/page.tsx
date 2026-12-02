import { ArrowLeft, ExternalLink, Gauge } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { cache } from "react";
import { SaveJobButton } from "@/components/jobs/save-job-button";
import { buttonVariants } from "@/components/ui/button";
import { getSession } from "@/lib/auth";
import { seekerTools } from "@/lib/auth-rules";
import { jdHref } from "@/lib/match-jd";
import { getJobDetail, getJobRedirect, jdSections, type JobDetail, type JobSkill } from "@/lib/jobs/detail";
import { LEVEL_LABEL, WORK_MODE_LABEL } from "@/lib/jobs/filters";
import { JobProvenance } from "@/components/jobs/job-provenance";
import { daysLeft, daysLeftLabel, employmentLabel, formatDay, formatSalary, salaryFull } from "@/lib/jobs/format";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createClient } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";

// S2-H04 (trang) + S2-H05 (hạn nộp, độ mới, nguồn) · US-06 · docs/ui/wireframe_jobs.png (màn 3).
// S3-H05 · US-14: tin gộp từ nhiều nguồn hiện "Có trên N trang" (JobProvenance); link cũ của tin
// đã bị gộp chuyển sang tin được giữ lại (api.job_redirect). Khách và mọi vai trò đều xem được.
// S4-H05 · US-17: người tìm việc đã đăng nhập thấy thêm nút ☆ Lưu (api.v_my_saved_jobs, api.save_job).

// generateMetadata và trang cùng cần dữ liệu: cache() để chỉ gọi DB một lần mỗi request.
const loadJob = cache(getJobDetail);

export async function generateMetadata({ params }: PageProps<"/viec-lam/[id]">): Promise<Metadata> {
  const { id } = await params;
  if (!isSupabaseConfigured) return { title: "Chi tiết việc làm" };
  const result = await loadJob(id).catch(() => null);
  if (!result) return { title: "Không tìm thấy việc làm" };
  const { job } = result;
  return { title: job.company_name ? `${job.title} · ${job.company_name}` : job.title };
}

export default async function JobDetailPage({ params }: PageProps<"/viec-lam/[id]">) {
  const { id } = await params;
  if (!isSupabaseConfigured) notFound();

  let result: Awaited<ReturnType<typeof getJobDetail>>;
  try {
    result = await loadJob(id);
  } catch (err) {
    console.error(err);
    return (
      <Shell>
        <div role="alert" className="grid justify-items-start gap-3 rounded-lg border p-6">
          <p>Chưa tải được tin tuyển dụng, thử lại.</p>
          <a href={`/viec-lam/${id}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
            Thử lại
          </a>
        </div>
      </Shell>
    );
  }
  if (!result) {
    // Gọi ngoài try/catch: redirect() ném lỗi đặc biệt để Next chuyển trang. 307 (không phải 308)
    // để trình duyệt không nhớ cứng nếu dữ liệu gộp tin thay đổi về sau.
    const target = await getJobRedirect(id);
    if (target) redirect(`/viec-lam/${target}`);
    notFound();
  }

  const { job, skills, complete } = result;
  const sections = jdSections(job);
  const viewer = await viewerState(id);

  return (
    <Shell>
      <JobHeader job={job} publicId={id} viewer={viewer} />
      <SkillTags skills={skills} />

      {sections.length > 0 ? (
        <div className="grid gap-6">
          {sections.map((s) => (
            <section key={s.key} aria-labelledby={`jd-${s.key}`} className="grid gap-2">
              <h2 id={`jd-${s.key}`} className="text-lg font-semibold">
                {s.title}
              </h2>
              <div className="text-sm leading-relaxed break-words whitespace-pre-line">{s.text.trim()}</div>
            </section>
          ))}
        </div>
      ) : (
        <p className="rounded-lg border p-4 text-sm text-muted-foreground">
          {complete
            ? "Tin này chưa có nội dung mô tả. Xem đầy đủ ở trang tuyển dụng gốc."
            : "Mô tả chi tiết đang được cập nhật. Xem đầy đủ ở trang tuyển dụng gốc."}
        </p>
      )}

      {job.apply_url && (
        <div className="border-t pt-4">
          <ApplyLink url={job.apply_url} />
        </div>
      )}
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto grid w-full max-w-4xl gap-6 px-4 py-6">
      <Link
        href="/viec-lam"
        className="inline-flex items-center gap-1 justify-self-start text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden /> Danh sách việc làm
      </Link>
      {children}
    </div>
  );
}

type Viewer = { kind: "seeker"; saved: boolean } | { kind: "guest" } | { kind: "none" };

/**
 * Nút của người tìm việc trên trang tin: seeker thấy Lưu + Chấm độ khớp; khách thấy Chấm độ khớp (bấm thì
 * đăng nhập rồi quay lại đúng tin); HR / admin không thấy. Lỗi đọc việc đã lưu thì coi như chưa lưu.
 */
async function viewerState(publicId: string): Promise<Viewer> {
  const kind = seekerTools(await getSession());
  if (kind !== "seeker") return { kind };
  const { data, error } = await (await createClient())
    .schema("api")
    .from("v_my_saved_jobs")
    .select("public_id")
    .eq("public_id", publicId)
    .maybeSingle();
  return { kind: "seeker", saved: !error && data != null };
}

function JobHeader({ job, publicId, viewer }: { job: JobDetail; publicId: string; viewer: Viewer }) {
  const meta = [
    job.company_name,
    job.provinces.length ? job.provinces.join(", ") : null,
    job.work_mode !== "unknown" ? WORK_MODE_LABEL[job.work_mode] : null,
    job.seniority !== "unknown" ? LEVEL_LABEL[job.seniority] : null,
    job.years_exp_min ? `≥ ${job.years_exp_min.toLocaleString("vi-VN")} năm kinh nghiệm` : null,
    employmentLabel(job.employment_type),
  ].filter(Boolean);

  // S2-H05: hạn nộp kèm số ngày còn lại; ≤ 3 ngày thì gắn nhãn "Sắp hết hạn".
  const days = job.valid_through ? daysLeft(job.valid_through) : null;
  const expiring = job.is_expiring_soon || (days !== null && days >= 0 && days <= 3);
  // Rê chuột lên mức lương: số đầy đủ, hoặc chuỗi gốc của tin; bỏ qua nếu trùng chữ đang hiện.
  const salaryText = formatSalary(job);
  const salaryHintRaw = salaryFull(job) ?? job.salary_raw?.trim();
  const salaryHint = salaryHintRaw && salaryHintRaw !== salaryText ? salaryHintRaw : undefined;

  return (
    <header className="grid gap-4 rounded-lg border p-5">
      <div className="grid gap-1">
        <h1 className="flex flex-wrap items-center gap-x-3 gap-y-1 text-2xl leading-tight font-semibold break-words">
          <span className="min-w-0 wrap-anywhere">{job.title}</span>
          {expiring && (
            <span className="rounded border border-destructive px-2 py-0.5 text-sm font-medium text-destructive">
              Sắp hết hạn
            </span>
          )}
        </h1>
        {meta.length > 0 && <p className="wrap-break-word text-muted-foreground">{meta.join(" · ")}</p>}
      </div>

      <dl className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
        <div>
          <dt className="text-muted-foreground">Mức lương</dt>
          <dd className="text-base font-semibold" title={salaryHint}>
            {salaryText}
          </dd>
        </div>
        {job.valid_through && days !== null && (
          <div>
            <dt className="text-muted-foreground">Hạn nộp</dt>
            <dd className="text-base font-semibold">
              {formatDay(job.valid_through)}{" "}
              <span className={cn("text-sm font-normal", expiring ? "text-destructive" : "text-muted-foreground")}>
                ({daysLeftLabel(days)})
              </span>
            </dd>
          </div>
        )}
        {job.job_family_name && (
          <div>
            <dt className="text-muted-foreground">Nhóm nghề</dt>
            <dd className="text-base font-semibold">{job.job_family_name}</dd>
          </div>
        )}
      </dl>

      <JobProvenance job={job} />

      <div className="flex flex-wrap gap-2">
        {job.apply_url && <ApplyLink url={job.apply_url} />}
        {viewer.kind === "seeker" && <SaveJobButton publicId={publicId} initialSaved={viewer.saved} size="default" />}
        {viewer.kind !== "none" && (
          // S5-H06: mở Chấm độ khớp với tin này chọn sẵn. Khách: proxy chuyển đăng nhập rồi quay lại đúng link.
          <Link
            href={jdHref({ tab: "tin", jobId: publicId, cvId: null })}
            className={buttonVariants({ variant: "outline" })}
            title={viewer.kind === "guest" ? "Đăng nhập để chấm CV của bạn với tin này" : undefined}
          >
            <Gauge className="size-4" aria-hidden />
            Chấm độ khớp với CV
          </Link>
        )}
      </div>
    </header>
  );
}

function ApplyLink({ url }: { url: string }) {
  return (
    <a href={url} target="_blank" rel="noopener noreferrer nofollow" className={buttonVariants()}>
      Ứng tuyển ở trang gốc <ExternalLink className="size-4" aria-hidden />
    </a>
  );
}

/** Kỹ năng bắt buộc / ưu tiên (api.v_job_skills, không có kỹ năng chỉ được nhắc). */
function SkillTags({ skills }: { skills: JobSkill[] }) {
  if (skills.length === 0) return null;
  const groups = [
    { level: "required", title: "Kỹ năng bắt buộc", tag: "border-primary bg-primary text-primary-foreground" },
    { level: "preferred", title: "Kỹ năng ưu tiên", tag: "border-dashed text-foreground" },
  ] as const;

  return (
    <section aria-label="Kỹ năng" className="grid gap-3">
      {groups.map((g) => {
        const items = skills.filter((s) => s.level === g.level);
        if (items.length === 0) return null;
        return (
          <div key={g.level} className="flex flex-wrap items-center gap-2">
            <h2 className="mr-1 text-sm font-medium">{g.title}:</h2>
            <ul className="flex flex-wrap gap-1.5">
              {items.map((s) => (
                <li key={s.skill_slug} className={cn("rounded-full border px-2.5 py-0.5 text-xs", g.tag)}>
                  {s.skill_name}
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </section>
  );
}
