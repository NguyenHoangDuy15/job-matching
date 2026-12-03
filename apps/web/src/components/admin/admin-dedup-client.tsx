"use client";

import {
  CheckCircle2,
  ExternalLink,
  GitMerge,
  LoaderCircle,
  Split,
  X,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { adminResolveDedupAction } from "@/app/actions/admin-dedup";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { formatDateTimeVN } from "@/lib/admin/crawl-runs";
import {
  DEDUP_MAX_NOTE,
  DEDUP_STATUS_CLASS,
  DEDUP_STATUS_LABEL,
  DEDUP_STATUS_TABS,
  buildDedupHref,
  buildLineDiff,
  fieldsDiffer,
  formatDedupSalary,
  formatSimilarityPct,
  type DedupDecision,
  type DedupQueueRow,
  type DedupStatus,
  type DiffLine,
} from "@/lib/admin/dedup";
import { cn } from "@/lib/utils";

// S7-T03 · US-32: Hàng đợi tin nghi trùng, so sánh 2 cột (tô khác biệt an toàn) và nút Gộp / Không gộp.

function pairKey(row: Pick<DedupQueueRow, "job_a" | "job_b">): string {
  return `${row.job_a}:${row.job_b}`;
}

export function AdminDedupClient({
  rows,
  status,
  page,
  totalCount,
  pageSize,
}: {
  rows: DedupQueueRow[];
  status: DedupStatus;
  page: number;
  totalCount: number;
  pageSize: number;
}) {
  const router = useRouter();
  const [selectedKey, setSelectedKey] = useState<string>(rows[0] ? pairKey(rows[0]) : "");
  const [note, setNote] = useState("");
  const [confirmDecision, setConfirmDecision] = useState<DedupDecision | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastSaved, setLastSaved] = useState<{
    message: string;
    decision: DedupDecision;
  } | null>(null);

  const activeRow =
    rows.find((r) => pairKey(r) === selectedKey) ?? rows[0] ?? null;

  const totalPages = Math.max(1, Math.ceil(totalCount / Math.max(1, pageSize)));

  async function handleConfirm() {
    if (!activeRow || !confirmDecision || submitting) return;
    setSubmitting(true);
    setError(null);
    const currentIdx = rows.findIndex((r) => pairKey(r) === pairKey(activeRow));
    const nextRow = rows[currentIdx + 1] ?? rows[currentIdx - 1] ?? null;
    try {
      const res = await adminResolveDedupAction({
        jobA: Number(activeRow.job_a),
        jobB: Number(activeRow.job_b),
        decision: confirmDecision,
        note,
      });
      if (!res.ok) {
        setError(res.error);
        return;
      }
      setConfirmDecision(null);
      setNote("");
      setLastSaved({ message: res.message, decision: res.decision });
      if (nextRow) setSelectedKey(pairKey(nextRow));
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="grid gap-5">
      {/* Tab trạng thái hàng chờ */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <nav aria-label="Lọc trạng thái hàng chờ" className="flex flex-wrap gap-2">
          {DEDUP_STATUS_TABS.map((tab) => (
            <Link
              key={tab.value}
              href={buildDedupHref(tab.value, 1)}
              aria-current={tab.value === status ? "page" : undefined}
              className={buttonVariants({
                variant: tab.value === status ? "default" : "outline",
                size: "sm",
              })}
            >
              {tab.label}
            </Link>
          ))}
        </nav>
        <span className="text-xs text-muted-foreground tabular-nums">
          Tổng {totalCount.toLocaleString("vi-VN")} cặp · Trang {page} / {totalPages}
        </span>
      </div>

      {lastSaved && (
        <Alert>
          <CheckCircle2 aria-hidden />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            <span>
              {lastSaved.message}{" "}
              <Link
                href={buildDedupHref(lastSaved.decision, 1)}
                className="font-medium underline underline-offset-4"
              >
                Xem lại trong mục {DEDUP_STATUS_LABEL[lastSaved.decision]}
              </Link>
            </span>
            <button
              type="button"
              onClick={() => setLastSaved(null)}
              aria-label="Đóng thông báo"
              className="text-muted-foreground hover:text-foreground"
            >
              <X className="size-4" />
            </button>
          </AlertDescription>
        </Alert>
      )}

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {rows.length === 0 ? (
        <div className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
          {status === "pending"
            ? "Không còn cặp tin nghi trùng nào đang chờ duyệt."
            : `Chưa có cặp tin nào ở trạng thái "${DEDUP_STATUS_LABEL[status]}".`}
        </div>
      ) : (
        <>
          {/* Danh sách cặp rút gọn để chọn nhanh */}
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">Điểm giống</th>
                  <th className="px-3 py-2 font-medium">Tin A (giữ lại nếu gộp)</th>
                  <th className="px-3 py-2 font-medium">Tin B (đóng nếu gộp)</th>
                  <th className="px-3 py-2 font-medium">Trạng thái</th>
                  <th className="px-3 py-2 text-right font-medium">So sánh</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const key = pairKey(r);
                  const selected = activeRow && pairKey(activeRow) === key;
                  return (
                    <tr
                      key={key}
                      className={cn("border-t", selected && "bg-primary/5")}
                    >
                      <td className="px-3 py-2 font-semibold tabular-nums whitespace-nowrap">
                        {formatSimilarityPct(r.similarity)}
                      </td>
                      <td className="px-3 py-2">
                        <div className="font-medium">{r.a_title}</div>
                        <div className="text-xs text-muted-foreground">
                          #{r.job_a} · {r.a_company_name ?? "—"} · {r.a_sources ?? "—"}
                        </div>
                      </td>
                      <td className="px-3 py-2">
                        <div className="font-medium">{r.b_title}</div>
                        <div className="text-xs text-muted-foreground">
                          #{r.job_b} · {r.b_company_name ?? "—"} · {r.b_sources ?? "—"}
                        </div>
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        <span
                          className={cn(
                            "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                            DEDUP_STATUS_CLASS[r.status],
                          )}
                        >
                          {DEDUP_STATUS_LABEL[r.status]}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap">
                        <Button
                          type="button"
                          size="xs"
                          variant={selected ? "default" : "outline"}
                          onClick={() => {
                            setSelectedKey(key);
                            setError(null);
                            setConfirmDecision(null);
                          }}
                        >
                          {selected ? "Đang xem" : "Mở so sánh"}
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Màn so sánh 2 cột cạnh nhau (desktop 2 cột, mobile xếp dọc có nhãn rõ) */}
          {activeRow && (
            <ComparisonPanel
              row={activeRow}
              note={note}
              onNoteChange={setNote}
              onRequestDecision={(d) => {
                setError(null);
                setConfirmDecision(d);
              }}
            />
          )}

          {/* Phân trang */}
          {totalPages > 1 && (
            <nav aria-label="Phân trang hàng đợi" className="flex items-center justify-between gap-3">
              <Link
                href={buildDedupHref(status, Math.max(1, page - 1))}
                aria-disabled={page <= 1}
                className={cn(
                  buttonVariants({ variant: "outline", size: "sm" }),
                  page <= 1 && "pointer-events-none opacity-50",
                )}
              >
                ← Trang trước
              </Link>
              <span className="text-xs text-muted-foreground tabular-nums">
                Trang {page} / {totalPages}
              </span>
              <Link
                href={buildDedupHref(status, Math.min(totalPages, page + 1))}
                aria-disabled={page >= totalPages}
                className={cn(
                  buttonVariants({ variant: "outline", size: "sm" }),
                  page >= totalPages && "pointer-events-none opacity-50",
                )}
              >
                Trang sau →
              </Link>
            </nav>
          )}
        </>
      )}

      {/* Hộp xác nhận Gộp / Không gộp */}
      {confirmDecision && activeRow && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="dialog-dedup-confirm"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <div className="grid w-full max-w-md gap-4 rounded-lg border bg-background p-5 shadow-lg">
            <h2 id="dialog-dedup-confirm" className="font-semibold">
              {confirmDecision === "merged"
                ? `Xác nhận gộp tin #${activeRow.job_b} vào #${activeRow.job_a}`
                : `Xác nhận Không gộp cặp #${activeRow.job_a} / #${activeRow.job_b}`}
            </h2>
            <p className="text-sm text-muted-foreground">
              {confirmDecision === "merged"
                ? "Hệ thống sẽ gọi core.merge_jobs: chuyển nguồn và tin đã lưu sang Tin A, đóng Tin B (close_reason = duplicate) và giữ chuyển hướng duplicate_of. Không xóa cứng tin."
                : "Cặp tin sẽ được đánh dấu distinct và pipeline khử trùng sẽ không đề xuất lại cặp này ở các lần chạy sau."}
            </p>
            {note.trim() && (
              <p className="rounded-md bg-muted/50 px-3 py-2 text-xs">
                Ghi chú: <span className="font-medium">{note.trim()}</span>
              </p>
            )}
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={submitting}
                onClick={() => setConfirmDecision(null)}
              >
                Hủy
              </Button>
              <Button
                type="button"
                size="sm"
                variant={confirmDecision === "merged" ? "default" : "secondary"}
                disabled={submitting}
                onClick={() => void handleConfirm()}
              >
                {submitting && <LoaderCircle className="animate-spin" aria-hidden />}
                {confirmDecision === "merged" ? "Xác nhận Gộp" : "Xác nhận Không gộp"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function ComparisonPanel({
  row,
  note,
  onNoteChange,
  onRequestDecision,
}: {
  row: DedupQueueRow;
  note: string;
  onNoteChange: (val: string) => void;
  onRequestDecision: (d: DedupDecision) => void;
}) {
  const salA = formatDedupSalary(
    row.a_salary_raw,
    row.a_salary_min_vnd,
    row.a_salary_max_vnd,
    row.a_salary_is_negotiable,
  );
  const salB = formatDedupSalary(
    row.b_salary_raw,
    row.b_salary_min_vnd,
    row.b_salary_max_vnd,
    row.b_salary_is_negotiable,
  );

  const descDiff = buildLineDiff(row.a_description, row.b_description);
  const reqDiff = buildLineDiff(row.a_requirements, row.b_requirements);

  return (
    <section aria-label="So sánh hai tin nghi trùng" className="grid gap-4 rounded-lg border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-3">
        <div>
          <h2 className="font-semibold">
            So sánh cặp #{row.job_a} và #{row.job_b} · Độ tương đồng{" "}
            <span className="text-primary tabular-nums">{formatSimilarityPct(row.similarity)}</span>
          </h2>
          <p className="text-xs text-muted-foreground">
            Vùng tô vàng là trường hoặc dòng chỉ xuất hiện ở một trong hai tin.
          </p>
        </div>
        <span
          className={cn(
            "inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium",
            DEDUP_STATUS_CLASS[row.status],
          )}
        >
          {DEDUP_STATUS_LABEL[row.status]}
        </span>
      </div>

      {/* 2 cột trên desktop, xếp dọc trên mobile */}
      <div className="grid gap-4 lg:grid-cols-2">
        <JobColumn
          badge="Tin A · Giữ lại khi gộp"
          badgeClass="bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200"
          jobId={row.job_a}
          title={row.a_title}
          company={row.a_company_name}
          provinces={row.a_provinces}
          sources={row.a_sources}
          salary={salA}
          postedAt={row.a_posted_at}
          validThrough={row.a_valid_through}
          status={row.a_status}
          applyUrl={row.a_apply_url}
          diff={{
            title: fieldsDiffer(row.a_title, row.b_title),
            company: fieldsDiffer(row.a_company_name, row.b_company_name),
            provinces: fieldsDiffer(row.a_provinces, row.b_provinces),
            sources: fieldsDiffer(row.a_sources, row.b_sources),
            salary: fieldsDiffer(salA, salB),
            dates:
              fieldsDiffer(row.a_posted_at, row.b_posted_at) ||
              fieldsDiffer(row.a_valid_through, row.b_valid_through),
          }}
          descLines={descDiff.linesA}
          reqLines={reqDiff.linesA}
        />

        <JobColumn
          badge="Tin B · Đóng khi gộp"
          badgeClass="bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200"
          jobId={row.job_b}
          title={row.b_title}
          company={row.b_company_name}
          provinces={row.b_provinces}
          sources={row.b_sources}
          salary={salB}
          postedAt={row.b_posted_at}
          validThrough={row.b_valid_through}
          status={row.b_status}
          applyUrl={row.b_apply_url}
          diff={{
            title: fieldsDiffer(row.a_title, row.b_title),
            company: fieldsDiffer(row.a_company_name, row.b_company_name),
            provinces: fieldsDiffer(row.a_provinces, row.b_provinces),
            sources: fieldsDiffer(row.a_sources, row.b_sources),
            salary: fieldsDiffer(salA, salB),
            dates:
              fieldsDiffer(row.a_posted_at, row.b_posted_at) ||
              fieldsDiffer(row.a_valid_through, row.b_valid_through),
          }}
          descLines={descDiff.linesB}
          reqLines={reqDiff.linesB}
        />
      </div>

      {/* Khu vực quyết định (pending) hoặc lịch sử quyết định (merged/distinct) */}
      {row.status === "pending" ? (
        <div className="grid gap-3 border-t pt-4">
          <label className="grid gap-1 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-medium">Ghi chú quyết định (tùy chọn)</span>
              <span className="tabular-nums text-muted-foreground">
                {note.trim().length} / {DEDUP_MAX_NOTE}
              </span>
            </div>
            <input
              type="text"
              maxLength={DEDUP_MAX_NOTE}
              value={note}
              onChange={(e) => onNoteChange(e.target.value)}
              placeholder="Ví dụ: Cùng vị trí đăng trên 2 trang / Khác cấp bậc tuyển..."
              className="h-9 rounded-md border border-input bg-background px-3 text-sm"
            />
          </label>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => onRequestDecision("distinct")}>
              <Split className="size-4" aria-hidden />
              Không gộp
            </Button>
            <Button type="button" size="sm" onClick={() => onRequestDecision("merged")}>
              <GitMerge className="size-4" aria-hidden />
              Gộp 2 tin
            </Button>
          </div>
        </div>
      ) : (
        <div className="grid gap-1 border-t pt-3 text-xs text-muted-foreground">
          <div>
            Người xử lý:{" "}
            <span className="font-medium text-foreground">
              {row.reviewer_name || row.reviewer_email || row.reviewed_by || "Hệ thống"}
            </span>
            {row.reviewed_at ? ` · Lúc ${formatDateTimeVN(row.reviewed_at)}` : ""}
          </div>
          {row.note && (
            <div>
              Ghi chú: <span className="text-foreground">{row.note}</span>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function JobColumn({
  badge,
  badgeClass,
  jobId,
  title,
  company,
  provinces,
  sources,
  salary,
  postedAt,
  validThrough,
  status,
  applyUrl,
  diff,
  descLines,
  reqLines,
}: {
  badge: string;
  badgeClass: string;
  jobId: number | string;
  title: string;
  company: string | null;
  provinces: string | null;
  sources: string | null;
  salary: string;
  postedAt: string | null;
  validThrough: string | null;
  status: string;
  applyUrl: string | null;
  diff: {
    title: boolean;
    company: boolean;
    provinces: boolean;
    sources: boolean;
    salary: boolean;
    dates: boolean;
  };
  descLines: DiffLine[];
  reqLines: DiffLine[];
}) {
  const hl = "rounded bg-amber-100/80 px-1 dark:bg-amber-950/70";
  return (
    <article className="grid content-start gap-3 rounded-lg border bg-muted/10 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={cn("inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium", badgeClass)}>
          {badge}
        </span>
        <span className="text-xs text-muted-foreground tabular-nums">
          #{jobId} · {status}
        </span>
      </div>

      <h3 className={cn("text-base font-semibold", diff.title && hl)}>{title}</h3>

      <dl className="grid gap-1.5 text-xs">
        <MetaRow label="Công ty" value={company ?? "—"} highlight={diff.company} />
        <MetaRow label="Địa điểm" value={provinces ?? "—"} highlight={diff.provinces} />
        <MetaRow label="Nguồn" value={sources ?? "—"} highlight={diff.sources} />
        <MetaRow label="Lương" value={salary} highlight={diff.salary} />
        <MetaRow
          label="Ngày đăng / hạn"
          value={`${postedAt ?? "—"} / ${validThrough ?? "—"}`}
          highlight={diff.dates}
        />
        {applyUrl && (
          <div className="flex items-baseline gap-2">
            <dt className="w-28 shrink-0 text-muted-foreground">Liên kết gốc</dt>
            <dd className="min-w-0 truncate">
              <a
                href={applyUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 underline underline-offset-4"
              >
                Mở tin gốc
                <ExternalLink className="size-3 shrink-0" aria-hidden />
              </a>
            </dd>
          </div>
        )}
      </dl>

      <DiffTextBlock title="Mô tả công việc" lines={descLines} />
      <DiffTextBlock title="Yêu cầu ứng viên" lines={reqLines} />
    </article>
  );
}

function MetaRow({
  label,
  value,
  highlight,
}: {
  label: string;
  value: string;
  highlight: boolean;
}) {
  return (
    <div className="flex items-baseline gap-2">
      <dt className="w-28 shrink-0 text-muted-foreground">{label}</dt>
      <dd
        className={cn(
          "min-w-0 font-medium text-foreground",
          highlight && "rounded bg-amber-100/80 px-1 dark:bg-amber-950/70",
        )}
      >
        {value}
      </dd>
    </div>
  );
}

function DiffTextBlock({ title, lines }: { title: string; lines: DiffLine[] }) {
  return (
    <div className="grid gap-1">
      <h4 className="text-xs font-semibold text-muted-foreground">{title}</h4>
      {lines.length === 0 ? (
        <p className="text-xs text-muted-foreground">Không có nội dung.</p>
      ) : (
        <div className="max-h-56 overflow-y-auto rounded-md border bg-background p-2.5 text-xs leading-relaxed">
          {lines.map((line, i) => (
            <p
              key={`${i}-${line.text.slice(0, 16)}`}
              className={cn(
                "mb-1 last:mb-0 whitespace-pre-wrap break-words",
                line.different && "rounded bg-amber-100/80 px-1 dark:bg-amber-950/70",
              )}
            >
              {line.text}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
