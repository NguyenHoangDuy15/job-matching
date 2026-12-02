"use client";

import { AlertTriangle, ExternalLink } from "lucide-react";
import Link from "next/link";
import { AiExplanation } from "@/components/explain/ai-explanation";
import { SaveJobButton } from "@/components/jobs/save-job-button";
import { ScoreBox } from "@/components/match/match-card";
import { Button, buttonVariants } from "@/components/ui/button";
import { WORK_MODE_LABEL, type WorkMode } from "@/lib/jobs/filters";
import { daysLeft, daysLeftLabel, formatDay } from "@/lib/jobs/format";
import { COMPONENT_INFO, COMPONENT_KEYS, numberVi, SCORE_DISCLAIMER } from "@/lib/match";
import {
  canActOnJob,
  componentSentence,
  droppedComponents,
  reportTitle,
  scoredAtText,
  splitWarnings,
  type SingleMatchResponse,
} from "@/lib/match-single";
import { cn } from "@/lib/utils";
import { ComponentTip } from "@/components/match/component-tip";

/**
 * Báo cáo kết quả chấm một JD (S5-H02 · US-20 · wireframe_match_jd màn 2): điểm + "Điểm tính thế nào?",
 * 4 thành phần mỗi phần một câu giải thích, cảnh báo khi thiếu thành phần, tóm tắt kỹ năng (bảng ở S5-H03),
 * Lưu việc / Xem tin / Ứng tuyển chỉ khi là tin còn mở trên JobMatch.
 */
export function JdReport({
  data: r,
  sample,
  elapsedMs,
  cvLabel,
  saved,
  onOtherCv,
  onOtherJd,
  permalink,
}: {
  data: SingleMatchResponse;
  sample: boolean;
  elapsedMs: number;
  cvLabel: string;
  saved: boolean;
  onOtherCv: () => void;
  onOtherJd: () => void;
  /** Đường dẫn mở lại kết quả này (S5-H05), có khi API đã lưu lượt chấm (request_id). */
  permalink?: string;
}) {
  const { score: scoreWarnings, profile } = splitWarnings(r.warnings);
  const dropped = droppedComponents(r.components);
  // API luôn gửi components_dropped khi thiếu thành phần; dự phòng khi thiếu để AC vẫn đạt.
  const dropWarning =
    dropped.length > 0 && !scoreWarnings.some((w) => w.code === "components_dropped")
      ? [{ code: "components_dropped", message_vi: `Điểm chỉ dựa trên ${4 - dropped.length}/4 thành phần, trọng số đã chia lại (tổng vẫn bằng 1).` }]
      : [];
  const warnings = [...scoreWarnings, ...dropWarning];
  const actJob = canActOnJob(r.job) ? r.job : null;
  const mode = r.job.work_mode in WORK_MODE_LABEL && r.job.work_mode !== "unknown" ? WORK_MODE_LABEL[r.job.work_mode as WorkMode] : null;
  const left = r.job.valid_through ? daysLeft(r.job.valid_through) : null;
  const meta = [
    r.job.company,
    r.job.provinces.join(", ") || null,
    mode,
    r.job.valid_through && left != null ? `hạn ${formatDay(r.job.valid_through)} (${daysLeftLabel(left)})` : null,
  ].filter(Boolean);

  return (
    <section aria-labelledby="jd-report-title" className="grid gap-4 rounded-lg border p-4">
      {sample && (
        <p className="rounded-lg border border-dashed px-3 py-2 text-xs text-muted-foreground">
          Đang hiện <b>dữ liệu mẫu</b>: máy này chưa đặt địa chỉ API chấm điểm (NEXT_PUBLIC_CV_API_URL).
        </p>
      )}

      <header className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 id="jd-report-title" className="min-w-0 text-lg font-semibold wrap-anywhere">
          {reportTitle(r)}
        </h2>
        {meta.length > 0 && <span className="min-w-0 text-sm wrap-break-word text-muted-foreground">{meta.join(" · ")}</span>}
        {r.source !== "job" && <span className="rounded border px-1.5 text-xs text-muted-foreground">{r.source === "file" ? "File" : "JD dán"}</span>}
        {/* Tên tệp CV dài không có dấu cách từng đẩy khung rộng hơn 375 px (S7-H04). */}
        <span className="min-w-0 text-xs wrap-anywhere text-muted-foreground sm:ml-auto">
          CV: {cvLabel} · chấm lúc {scoredAtText(r.scored_at)} · trả lời trong {numberVi(elapsedMs / 1000, 1)} giây
          {permalink && (
            <>
              {" · "}
              <Link href={permalink} className="text-primary underline underline-offset-2">
                Đường dẫn kết quả
              </Link>
            </>
          )}
        </span>
      </header>

      <div className="grid gap-x-5 gap-y-4 md:grid-cols-[7rem_minmax(0,1fr)] xl:grid-cols-[7rem_minmax(0,1fr)_18rem]">
        <div className="grid content-start gap-2">
          <ScoreBox result={r} className="sm:row-span-1" />
          {r.job.in_corpus && (
            <p className="text-center text-xs text-muted-foreground">Ở Việc phù hợp tin này cũng {numberVi(r.score, 1)} điểm</p>
          )}
        </div>

        <div className="grid min-w-0 content-start gap-3">
          <dl className="grid gap-x-3 gap-y-2 text-sm sm:grid-cols-[7rem_6rem_6rem_minmax(0,1fr)] sm:items-center">
            {COMPONENT_KEYS.map((k) => {
              const v = r.components[k];
              return (
                <div key={k} className="contents">
                  <dt className={cn("flex items-center gap-1 font-medium", v == null && "text-muted-foreground")}>
                    {k} · {COMPONENT_INFO[k].label}
                    <ComponentTip k={k} />
                  </dt>
                  <dd aria-hidden className="m-0 hidden sm:block">
                    {v == null ? (
                      <div className="h-2 rounded-full border border-dashed border-muted-foreground/50" />
                    ) : (
                      <div className="h-2 overflow-hidden rounded-full bg-muted">
                        <div className="h-full rounded-full bg-primary" style={{ width: `${Math.round(v * 100)}%` }} />
                      </div>
                    )}
                  </dd>
                  <dd className={cn("m-0 tabular-nums", v == null ? "text-xs text-muted-foreground" : "font-medium")}>
                    {v == null ? "không áp dụng" : numberVi(v, 2)}
                  </dd>
                  <dd className={cn("m-0 mb-1 text-xs sm:mb-0", v == null ? "text-muted-foreground" : "")}>
                    {componentSentence(k, r)}
                  </dd>
                </div>
              );
            })}
          </dl>

          {warnings.length > 0 && (
            <div role="alert" className="grid gap-1 rounded-lg border border-destructive/50 bg-destructive/5 p-3 text-sm text-destructive">
              {warnings.map((w) => (
                <p key={w.code} className="flex gap-2">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
                  <span>{w.message_vi}</span>
                </p>
              ))}
            </div>
          )}
          {profile && (
            <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100">
              {profile.message_vi}{" "}
              <Link href={`/ho-so/${r.cv_id}/xac-nhan`} className="font-medium underline underline-offset-2">
                Xác nhận hồ sơ
              </Link>
            </p>
          )}
          <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100">
            {r.note || SCORE_DISCLAIMER} Sửa hồ sơ kỹ năng ở{" "}
            <Link href="/ho-so" className="underline underline-offset-2">
              Hồ sơ CV
            </Link>{" "}
            để điểm sát hơn.
          </p>
          <p className="text-xs text-muted-foreground">{r.explanation}</p>
          <AiExplanation requestId={r.request_id} rank={1} auto sample={sample} />
        </div>

        <aside className="grid content-start gap-3 rounded-lg border p-3 text-sm md:col-span-2 xl:col-span-1">
          <h3 className="font-medium">Tóm tắt kỹ năng</h3>
          <ul className="grid gap-1.5">
            <li className="flex items-center gap-2">
              <span className="rounded-full border border-destructive/60 bg-destructive/5 px-2 text-xs leading-5 text-red-700 dark:text-red-400">
                Còn thiếu {r.gap.missing.length}
              </span>
              {r.gap.missing.some((s) => s.level === "required") && (
                <span className="text-xs text-destructive">
                  {r.gap.missing.filter((s) => s.level === "required").length} bắt buộc
                </span>
              )}
            </li>
            <li>
              <span className="rounded-full border border-dashed border-foreground/50 px-2 text-xs leading-5">
                Chưa thể hiện rõ {r.gap.weak.length}
              </span>
            </li>
            <li>
              <span className="rounded-full bg-primary px-2 text-xs leading-5 text-primary-foreground">
                Có bằng chứng {r.gap.strong.length}
              </span>
            </li>
          </ul>
          <a href="#gap-title" className="text-xs text-primary underline underline-offset-2">
            Xem bảng so từng kỹ năng
          </a>

          {actJob ? (
            <div className="flex flex-wrap gap-2">
              <SaveJobButton publicId={actJob.public_id} initialSaved={saved} disabled={sample} />
              {sample ? (
                <span className={cn(buttonVariants({ variant: "outline", size: "sm" }), "opacity-50")} title="Dữ liệu mẫu" aria-disabled="true">
                  Xem tin
                </span>
              ) : (
                <Link href={`/viec-lam/${actJob.public_id}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
                  Xem tin
                </Link>
              )}
              {r.job.apply_url &&
                (sample ? (
                  <span className={cn(buttonVariants({ size: "sm" }), "opacity-50")} title="Dữ liệu mẫu" aria-disabled="true">
                    Ứng tuyển ở trang gốc <ExternalLink aria-hidden />
                  </span>
                ) : (
                  <a href={r.job.apply_url} target="_blank" rel="noopener noreferrer" className={buttonVariants({ size: "sm" })}>
                    Ứng tuyển ở trang gốc <ExternalLink aria-hidden />
                  </a>
                ))}
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">
              {r.job.origin === "user_paste"
                ? "JD bạn dán hoặc tải lên không phải tin trên JobMatch nên không có Lưu việc, Xem tin, Ứng tuyển."
                : "Tin này đã đóng nên không lưu hay ứng tuyển được."}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="outline" size="sm" onClick={onOtherCv}>
              Chấm với CV khác
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={onOtherJd}>
              Chấm JD khác
            </Button>
          </div>
        </aside>
      </div>
    </section>
  );
}
