import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  FileX2,
  Lock,
  MinusCircle,
} from "lucide-react";
import Link from "next/link";
import { AiExplanation } from "@/components/explain/ai-explanation";
import { HrCandidateReview } from "@/components/hr/hr-candidate-review";
import { HrCvKeepToggle } from "@/components/hr/hr-cv-keep-toggle";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { cvExtension } from "@/lib/cv";
import { formatBytes } from "@/lib/cv-file";
import {
  EVIDENCE_LEVEL_LABEL,
  buildCandidateEvidenceGroups,
  hrCandidateFileHref,
  type CandidateDetailPayload,
  type EvidenceRow,
} from "@/lib/hr/candidate-detail";
import {
  REVIEW_STATUS_CLASS,
  REVIEW_STATUS_LABEL,
  formatScoreComponent,
  formatScoreH,
  toNumeric,
} from "@/lib/hr/hr-rank";
import { cn } from "@/lib/utils";

// S6-T05 · US-25: Chi tiết ứng viên & xem CV gốc.
// Bảng 3 nhóm Thiếu / Yếu / Mạnh + khung xem CV gốc đi qua signed URL TTL 300s (route /tep).
// Tuyệt đối không nhận hay hiển thị storage_path nội bộ.

export function HrCandidateDetail({
  detail,
}: {
  detail: Omit<CandidateDetailPayload, "candidate"> & {
    candidate: Omit<CandidateDetailPayload["candidate"], "storage_path">;
  };
}) {
  const { job, candidate, ranking, cv_skills: cvSkills, review } = detail;
  const groups = buildCandidateEvidenceGroups(ranking?.gap, job.skills ?? [], cvSkills ?? []);
  const isPdf = cvExtension(candidate.mime) === "pdf";
  const years = toNumeric(candidate.years_exp);

  return (
    <div className="grid gap-6">
      {/* Thanh tiêu đề & điều hướng */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-base font-semibold">{candidate.display_name}</span>
            <span
              className={cn(
                "inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium",
                REVIEW_STATUS_CLASS[review.status],
              )}
            >
              {REVIEW_STATUS_LABEL[review.status]}
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            Ứng tuyển vị trí: <span className="font-medium text-foreground">{job.title}</span>
            {candidate.target_title ? ` · Chức danh trong CV: ${candidate.target_title}` : ""}
            {years !== null ? ` · ${years.toLocaleString("vi-VN")} năm kinh nghiệm` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href={`/hr/tin-tuyen-dung/${job.id}/ung-vien`}
            className={buttonVariants({ variant: "outline", size: "sm" })}
          >
            ← Danh sách xếp hạng
          </Link>
        </div>
      </div>

      {/* Bố cục 2 cột trên desktop: trái là điểm & bảng 3 nhóm, phải là khung xem CV gốc */}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div className="grid min-w-0 gap-5">
          {/* Thẻ điểm tổng & 4 thành phần */}
          <section aria-label="Điểm đánh giá" className="grid gap-3 rounded-lg border p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="font-semibold">Điểm độ khớp</h2>
              {ranking ? (
                <span className="text-xs text-muted-foreground">
                  Hạng #{ranking.rank} · {ranking.engine_version}
                </span>
              ) : (
                <span className="text-xs text-muted-foreground">Chưa nằm trong lần xếp hạng gần nhất</span>
              )}
            </div>

            {ranking ? (
              <>
                <div className="grid grid-cols-5 gap-2 text-center">
                  <ScoreBox label="Tổng H" value={formatScoreH(ranking.score_h)} primary />
                  <ScoreBox label="K (Từ khóa)" value={formatScoreComponent(ranking.k)} />
                  <ScoreBox label="M (Kỹ năng)" value={formatScoreComponent(ranking.m)} />
                  <ScoreBox label="E (Ngữ nghĩa)" value={formatScoreComponent(ranking.e)} />
                  <ScoreBox label="X (Kinh nghiệm)" value={formatScoreComponent(ranking.x)} />
                </div>
                {ranking.explanation && (
                  <p className="text-xs text-muted-foreground">{ranking.explanation}</p>
                )}
                <AiExplanation requestId={ranking.request_id} rank={ranking.rank} auto />
              </>
            ) : (
              <p className="text-sm text-muted-foreground">
                Hãy bấm &quot;Chấm &amp; xếp hạng ứng viên&quot; ở trang Danh sách xếp hạng để tính điểm K/M/E/X.
              </p>
            )}
          </section>

          {/* S6-T06: Đánh giá Mới / Shortlist / Loại và ghi chú nội bộ */}
          <HrCandidateReview
            jobId={job.id}
            cvId={candidate.cv_id}
            initialStatus={review.status}
            initialNote={review.note}
            initialUpdatedAt={review.updated_at}
          />

          {/* Bảng bằng chứng 3 nhóm: Thiếu / Yếu / Mạnh */}
          <section aria-label="Bảng bằng chứng kỹ năng 3 nhóm" className="grid gap-4">
            <EvidenceGroupCard
              title="Thiếu"
              subtitle="JD yêu cầu nhưng CV chưa có bằng chứng"
              tone="missing"
              rows={groups.missing}
              emptyText="Ứng viên không thiếu kỹ năng nào trong JD."
            />
            <EvidenceGroupCard
              title="Yếu"
              subtitle="Có kỹ năng nhưng chỉ liệt kê hoặc khớp qua kỹ năng liên quan"
              tone="weak"
              rows={groups.weak}
              emptyText="Không có kỹ năng nào ở mức yếu."
            />
            <EvidenceGroupCard
              title="Mạnh"
              subtitle="Đáp ứng tốt, có trích dẫn từ CV đã che PII"
              tone="strong"
              rows={groups.strong}
              emptyText="Chưa có kỹ năng nào có bằng chứng mạnh trong CV."
            />
          </section>
        </div>

        {/* Cột phải: Xem CV gốc qua signed URL 5 phút */}
        <section
          aria-label="CV gốc ứng viên"
          className="grid min-w-0 content-start gap-3 rounded-lg border p-4 lg:sticky lg:top-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex min-w-0 items-center gap-2 text-sm font-semibold">
              <FileText className="size-4 shrink-0" aria-hidden />
              <span className="truncate" title={candidate.display_name}>
                CV gốc: {candidate.display_name}
              </span>
            </h2>
            <span className="text-xs text-muted-foreground">{formatBytes(candidate.size_bytes)}</span>
          </div>

          {!candidate.file_available ? (
            <Alert>
              <FileX2 aria-hidden />
              <AlertTitle>File CV gốc đã bị xóa theo chính sách lưu trữ</AlertTitle>
              <AlertDescription>
                Tệp gốc không còn trên hệ thống lưu trữ (đã hết hạn lưu trữ hoặc bị dọn tự động). Bạn vẫn xem
                được bảng bằng chứng kỹ năng và điểm đánh giá đã che PII ở bên cạnh.
              </AlertDescription>
            </Alert>
          ) : (
            <>
              <div className="flex flex-wrap gap-2">
                {isPdf && (
                  <a
                    href={hrCandidateFileHref(job.id, candidate.cv_id)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={buttonVariants({ variant: "outline", size: "sm" })}
                  >
                    <ExternalLink aria-hidden />
                    Mở trong tab mới
                  </a>
                )}
                <a
                  href={hrCandidateFileHref(job.id, candidate.cv_id, true)}
                  className={buttonVariants({ variant: "outline", size: "sm" })}
                >
                  <Download aria-hidden />
                  Tải về
                </a>
              </div>

              {isPdf ? (
                <object
                  data={hrCandidateFileHref(job.id, candidate.cv_id)}
                  type="application/pdf"
                  aria-label={`CV gốc: ${candidate.display_name}`}
                  className="h-[68vh] w-full rounded-lg border bg-muted lg:h-[calc(100vh-14rem)]"
                >
                  <div className="grid h-full content-center justify-items-center gap-2 p-4 text-center text-sm text-muted-foreground">
                    <p>Trình duyệt không hỗ trợ hiển thị PDF trực tiếp.</p>
                    <p>Hãy bấm &quot;Mở trong tab mới&quot; hoặc &quot;Tải về&quot; ở trên.</p>
                  </div>
                </object>
              ) : (
                <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
                  Trình duyệt không xem trực tiếp được file DOCX. Hãy bấm &quot;Tải về&quot; để mở bằng Word
                  hoặc Google Docs.
                </p>
              )}

              <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Lock className="size-3 shrink-0" aria-hidden />
                Liên kết xem file được tạo mới cho phiên HR công ty bạn, tự hết hạn sau 5 phút và không lưu cache.
              </p>
            </>
          )}

          {/* S6-T08: Chính sách lưu trữ 30 ngày & bật/tắt giữ lại CV */}
          <HrCvKeepToggle
            jobId={job.id}
            cvId={candidate.cv_id}
            initialKeep={candidate.keep}
            deleteAfter={candidate.delete_after}
          />
        </section>
      </div>
    </div>
  );
}

function ScoreBox({
  label,
  value,
  primary = false,
}: {
  label: string;
  value: string;
  primary?: boolean;
}) {
  return (
    <div className={cn("grid gap-0.5 rounded-md border p-2", primary ? "bg-primary/5 border-primary/40" : "bg-muted/20")}>
      <span className="text-[11px] text-muted-foreground">{label}</span>
      <span className={cn("font-semibold tabular-nums", primary ? "text-lg text-primary" : "text-sm")}>
        {value}
      </span>
    </div>
  );
}

function EvidenceGroupCard({
  title,
  subtitle,
  tone,
  rows,
  emptyText,
}: {
  title: string;
  subtitle: string;
  tone: "missing" | "weak" | "strong";
  rows: EvidenceRow[];
  emptyText: string;
}) {
  const Icon = tone === "missing" ? MinusCircle : tone === "weak" ? AlertTriangle : CheckCircle2;
  const toneClass =
    tone === "missing"
      ? "text-red-700 dark:text-red-300"
      : tone === "weak"
        ? "text-amber-700 dark:text-amber-300"
        : "text-emerald-700 dark:text-emerald-300";

  return (
    <div className="grid gap-3 rounded-lg border p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className={cn("flex items-center gap-1.5 font-semibold", toneClass)}>
          <Icon className="size-4 shrink-0" aria-hidden />
          {title}
          <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-foreground tabular-nums">
            {rows.length}
          </span>
        </h3>
        <span className="text-xs text-muted-foreground">{subtitle}</span>
      </div>

      {rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">{emptyText}</p>
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <table className="w-full min-w-[480px] text-sm">
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-1.5 font-medium">Kỹ năng</th>
                <th className="px-3 py-1.5 font-medium">Loại</th>
                <th className="px-3 py-1.5 font-medium">Bằng chứng</th>
                <th className="px-3 py-1.5 font-medium">Trích dẫn (đã che PII)</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.skillId} className="border-t align-top">
                  <td className="px-3 py-2 font-medium">{r.name}</td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <span
                      className={cn(
                        "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                        r.reqLevel === "required"
                          ? "bg-foreground/10 text-foreground"
                          : "bg-muted text-muted-foreground",
                      )}
                    >
                      {r.reqLevel === "required" ? "Bắt buộc" : "Ưu tiên"}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-xs whitespace-nowrap text-muted-foreground">
                    {r.evidenceLevel ? (EVIDENCE_LEVEL_LABEL[r.evidenceLevel] ?? r.evidenceLevel) : "Chưa thấy"}
                  </td>
                  <td className="px-3 py-2 text-xs text-muted-foreground">
                    {r.evidence ? <q>{r.evidence}</q> : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
