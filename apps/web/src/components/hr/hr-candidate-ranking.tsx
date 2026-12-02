"use client";

import { AlertTriangle, FilterX, LoaderCircle, Sparkles, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { browserAuth, MatchErrorBox } from "@/components/match/match-results";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatDateTimeVN } from "@/lib/admin/crawl-runs";
import {
  REVIEW_STATUS_CLASS,
  REVIEW_STATUS_LABEL,
  TOP_N_OPTIONS,
  filterAndSliceCandidates,
  formatScoreComponent,
  formatScoreH,
  toNumeric,
  triggerHrRank,
  type RankedCandidateRow,
  type TopNOption,
} from "@/lib/hr/hr-rank";
import type { MatchError } from "@/lib/match-errors";
import { cn } from "@/lib/utils";

// S6-T04 · US-25: Bảng xếp hạng ứng viên của HR.
// Tập kết quả đọc từ api.v_hr_ranked_candidates đúng 1 lần ở server;
// đổi N (5/10/20/Tất cả) và lọc năm KN / kỹ năng bắt buộc chạy hoàn toàn tại client (0 request chấm mới).

export function HrCandidateRanking({
  jobId,
  jobTitle,
  requiredSkills,
  initialCandidates,
  parsedCount,
  failedCount,
  latestBatchId,
}: {
  jobId: number;
  jobTitle: string;
  requiredSkills: { slug: string; name: string }[];
  initialCandidates: RankedCandidateRow[];
  parsedCount: number;
  failedCount: number;
  latestBatchId: string | null;
}) {
  const router = useRouter();
  const [topN, setTopN] = useState<TopNOption>(10);
  const [minYearsText, setMinYearsText] = useState("");
  const [selectedSkills, setSelectedSkills] = useState<string[]>([]);
  const [ranking, setRanking] = useState(false);
  const [rankError, setRankError] = useState<MatchError | null>(null);

  const minYears = useMemo(() => {
    const raw = minYearsText.trim().replace(",", ".");
    if (!raw) return null;
    const n = Number(raw);
    return Number.isFinite(n) && n >= 0 ? n : null;
  }, [minYearsText]);

  const { filtered, visible } = useMemo(
    () =>
      filterAndSliceCandidates(
        initialCandidates,
        { minYears, requiredSkills: selectedSkills },
        topN,
      ),
    [initialCandidates, minYears, selectedSkills, topN],
  );

  const hasFilters = minYears !== null || selectedSkills.length > 0;
  const meta = initialCandidates[0] ?? null;

  function toggleSkill(slug: string) {
    setSelectedSkills((prev) =>
      prev.includes(slug) ? prev.filter((s) => s !== slug) : [...prev, slug],
    );
  }

  function clearFilters() {
    setMinYearsText("");
    setSelectedSkills([]);
  }

  async function runRanking() {
    setRanking(true);
    setRankError(null);
    try {
      const outcome = await triggerHrRank(jobId, { auth: browserAuth() });
      if (!outcome.ok) {
        setRankError(outcome.error);
        return;
      }
      router.refresh();
    } finally {
      setRanking(false);
    }
  }

  return (
    <div className="grid gap-6">
      {/* Tiêu đề & hành động */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-0.5">
          <p className="text-sm font-medium">{jobTitle}</p>
          <p className="text-xs text-muted-foreground">
            {parsedCount} CV đã đọc xong sẵn sàng chấm
            {failedCount > 0 ? ` · ${failedCount} CV lỗi (ẩn khỏi bảng xếp hạng)` : ""}
            {meta ? ` · Xếp hạng gần nhất lúc ${formatDateTimeVN(meta.ranked_at)}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            disabled={ranking || parsedCount === 0}
            onClick={() => void runRanking()}
          >
            {ranking ? (
              <LoaderCircle className="animate-spin" aria-hidden />
            ) : (
              <Sparkles className="size-3.5" aria-hidden />
            )}
            {ranking
              ? "Đang chấm xếp hạng…"
              : initialCandidates.length > 0
                ? "Chấm lại toàn bộ CV"
                : "Chấm & xếp hạng ứng viên"}
          </Button>
          <Link href={`/hr/tin-tuyen-dung/${jobId}/tai-cv`} className={buttonVariants({ variant: "outline", size: "sm" })}>
            Tải lô CV
          </Link>
          <Link href={`/hr/tin-tuyen-dung/${jobId}`} className={buttonVariants({ variant: "ghost", size: "sm" })}>
            ← Về JD
          </Link>
        </div>
      </div>

      {failedCount > 0 && (
        <Alert>
          <AlertTriangle aria-hidden />
          <AlertTitle>{failedCount} CV xử lý thất bại không đưa vào bảng xếp hạng</AlertTitle>
          <AlertDescription>
            Chỉ các CV đã đọc thành công (parsed) mới được chấm điểm.
            {latestBatchId && (
              <>
                {" "}
                <Link
                  href={`/hr/tin-tuyen-dung/${jobId}/lo-cv/${latestBatchId}`}
                  className="font-medium underline underline-offset-4"
                >
                  Xem màn tiến độ lô để kiểm tra file lỗi
                </Link>
                .
              </>
            )}
          </AlertDescription>
        </Alert>
      )}

      {rankError && <MatchErrorBox error={rankError} onRetry={() => void runRanking()} />}

      {/* Trạng thái rỗng trước khi chấm */}
      {initialCandidates.length === 0 ? (
        <div className="grid justify-items-center gap-3 rounded-lg border-2 border-dashed p-10 text-center">
          <UploadCloud className="size-8 text-muted-foreground" aria-hidden />
          <p className="font-medium">
            {parsedCount === 0
              ? "Chưa có CV nào xử lý xong cho JD này"
              : `Đã có ${parsedCount} CV sẵn sàng để chấm xếp hạng`}
          </p>
          <p className="max-w-md text-sm text-muted-foreground">
            {parsedCount === 0
              ? "Tải một lô CV ứng viên (PDF/DOCX hoặc ZIP) và đợi hệ thống đọc xong trước khi chấm."
              : "Hệ thống sẽ chấm toàn bộ CV đã đọc xong một lần và lưu kết quả. Sau đó bạn có thể lọc và đổi Top N tức thì."}
          </p>
          {parsedCount === 0 ? (
            <Link href={`/hr/tin-tuyen-dung/${jobId}/tai-cv`} className={buttonVariants({ size: "sm" })}>
              Tải lô CV ngay
            </Link>
          ) : (
            <Button type="button" size="sm" disabled={ranking} onClick={() => void runRanking()}>
              {ranking && <LoaderCircle className="animate-spin" aria-hidden />}
              Chấm & xếp hạng {parsedCount} ứng viên
            </Button>
          )}
        </div>
      ) : (
        <>
          {/* Thanh chọn N + lọc hoàn toàn tại client */}
          <section aria-label="Chọn Top N và bộ lọc ứng viên" className="grid gap-4 rounded-lg border p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Chọn số lượng Top N">
                <span className="mr-1 text-xs font-medium text-muted-foreground">Hiển thị:</span>
                {TOP_N_OPTIONS.map((opt) => (
                  <Button
                    key={String(opt.value)}
                    type="button"
                    size="xs"
                    variant={topN === opt.value ? "default" : "outline"}
                    onClick={() => setTopN(opt.value)}
                  >
                    {opt.label}
                  </Button>
                ))}
              </div>
              <span className="text-xs text-muted-foreground tabular-nums">
                Đang hiện {visible.length} / {filtered.length} ứng viên phù hợp bộ lọc (tổng {initialCandidates.length} đã chấm)
              </span>
            </div>

            <div className="grid gap-3 md:grid-cols-[12rem_minmax(0,1fr)]">
              <label className="grid content-start gap-1 text-xs">
                <span className="font-medium text-foreground">Kinh nghiệm tối thiểu (năm)</span>
                <Input
                  inputMode="decimal"
                  value={minYearsText}
                  placeholder="VD: 2"
                  className="h-8"
                  onChange={(e) => setMinYearsText(e.target.value)}
                />
              </label>

              <div className="grid content-start gap-1.5 text-xs">
                <span className="font-medium text-foreground">Lọc theo kỹ năng bắt buộc của JD</span>
                {requiredSkills.length === 0 ? (
                  <p className="text-muted-foreground">JD chưa gắn kỹ năng bắt buộc nào.</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {requiredSkills.map((sk) => {
                      const active = selectedSkills.includes(sk.slug);
                      return (
                        <button
                          key={sk.slug}
                          type="button"
                          aria-pressed={active}
                          onClick={() => toggleSkill(sk.slug)}
                          className={cn(
                            "rounded-full border px-2.5 py-0.5 text-xs transition-colors",
                            active
                              ? "border-primary bg-primary font-medium text-primary-foreground"
                              : "bg-background hover:bg-muted",
                          )}
                        >
                          {sk.name}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            {hasFilters && (
              <div className="flex items-center justify-end">
                <Button type="button" variant="ghost" size="xs" onClick={clearFilters}>
                  <FilterX className="size-3.5" aria-hidden />
                  Xóa bộ lọc
                </Button>
              </div>
            )}
          </section>

          {/* Bảng kết quả xếp hạng */}
          {visible.length === 0 ? (
            <div className="grid justify-items-center gap-2 rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
              <p>Không có ứng viên nào đáp ứng bộ lọc hiện tại.</p>
              <Button type="button" variant="outline" size="xs" onClick={clearFilters}>
                Xóa bộ lọc để xem lại {initialCandidates.length} ứng viên
              </Button>
            </div>
          ) : (
            <div className="overflow-x-auto rounded-lg border">
              <table className="w-full min-w-[780px] text-sm">
                <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2 font-medium">#</th>
                    <th className="px-3 py-2 font-medium">Ứng viên</th>
                    <th className="px-3 py-2 text-right font-medium">Điểm H</th>
                    <th className="px-3 py-2 text-center font-medium" title="Từ khóa">K</th>
                    <th className="px-3 py-2 text-center font-medium" title="Kỹ năng">M</th>
                    <th className="px-3 py-2 text-center font-medium" title="Ngữ nghĩa">E</th>
                    <th className="px-3 py-2 text-center font-medium" title="Kinh nghiệm">X</th>
                    <th className="px-3 py-2 text-right font-medium">Năm KN</th>
                    <th className="px-3 py-2 font-medium">Trạng thái</th>
                    <th className="px-3 py-2 text-right font-medium">Chi tiết</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((c) => {
                    const yrs = toNumeric(c.years_exp);
                    const detailHref = `/hr/tin-tuyen-dung/${jobId}/ung-vien/${c.cv_id}`;
                    return (
                      <tr key={c.cv_id} className="border-t">
                        <td className="px-3 py-2.5 font-medium tabular-nums text-muted-foreground">{c.rank}</td>
                        <td className="px-3 py-2.5">
                          <div className="grid gap-0.5">
                            <Link href={detailHref} className="font-medium hover:underline">
                              {c.display_name}
                            </Link>
                            {c.target_title && (
                              <span className="text-xs text-muted-foreground">{c.target_title}</span>
                            )}
                            {c.explanation && (
                              <span className="text-xs text-muted-foreground">{c.explanation}</span>
                            )}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-right font-semibold tabular-nums">
                          {formatScoreH(c.score_h)}
                        </td>
                        <td className="px-3 py-2.5 text-center tabular-nums text-xs">{formatScoreComponent(c.k)}</td>
                        <td className="px-3 py-2.5 text-center tabular-nums text-xs">{formatScoreComponent(c.m)}</td>
                        <td className="px-3 py-2.5 text-center tabular-nums text-xs">{formatScoreComponent(c.e)}</td>
                        <td className="px-3 py-2.5 text-center tabular-nums text-xs">{formatScoreComponent(c.x)}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums whitespace-nowrap">
                          {yrs !== null ? `${yrs.toLocaleString("vi-VN")} năm` : "—"}
                        </td>
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          <span
                            className={cn(
                              "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                              REVIEW_STATUS_CLASS[c.review_status],
                            )}
                          >
                            {REVIEW_STATUS_LABEL[c.review_status]}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-right whitespace-nowrap">
                          <Link
                            href={detailHref}
                            className={buttonVariants({ variant: "outline", size: "xs" })}
                          >
                            Xem chi tiết
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
