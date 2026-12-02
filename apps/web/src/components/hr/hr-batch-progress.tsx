"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileText,
  LoaderCircle,
  Radio,
  RefreshCw,
  RotateCw,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { formatBytes } from "@/lib/cv-file";
import {
  BATCH_STATUS_CLASS,
  BATCH_STATUS_LABEL,
  CV_STATUS_LABEL,
  mapParseErrorVi,
  mergeRealtimeCvUpdate,
  retryBatchCvErrorMessage,
  rowsToBatchSnapshot,
  summarizeBatch,
  type BatchFileItem,
  type BatchMeta,
  type BatchProgressRow,
  type CvParseStatus,
} from "@/lib/hr/batch-progress";
import { requestCvParse } from "@/lib/hr/cv-parse-trigger";
import { createClient } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";

// S6-T03 · US-24: Màn tiến độ xử lý lô CV theo thời gian thực.
// Nguồn: api.v_hr_cv_batch_progress (migration 0035) + Supabase Realtime trên app.cvs (migration 0034).
// Tự đồng bộ lại khi Realtime reconnect hoặc polling mỗi 4 giây trong lúc lô chưa kết thúc.

type TabFilter = "all" | "in_progress" | "parsed" | "failed";

const POLL_MS = 4_000;

export function HrBatchProgress({
  jobId,
  jobTitle,
  initialMeta,
  initialItems,
}: {
  jobId: number;
  jobTitle: string;
  initialMeta: BatchMeta;
  initialItems: BatchFileItem[];
}) {
  const [meta, setMeta] = useState<BatchMeta>(initialMeta);
  const [items, setItems] = useState<BatchFileItem[]>(initialItems);
  const [tab, setTab] = useState<TabFilter>("all");
  const [liveMode, setLiveMode] = useState<"connecting" | "realtime" | "polling">("connecting");
  const [syncing, setSyncing] = useState(false);
  const [retryingIds, setRetryingIds] = useState<ReadonlySet<string>>(() => new Set());
  const [actionError, setActionError] = useState<string | null>(null);

  const summary = useMemo(() => summarizeBatch(items, meta.fileCount), [items, meta.fileCount]);
  const isTerminalRef = useRef(summary.isTerminal);
  useEffect(() => {
    isTerminalRef.current = summary.isTerminal;
  }, [summary.isTerminal]);

  const fetchSnapshot = useCallback(async () => {
    setSyncing(true);
    try {
      const { data, error } = await createClient()
        .schema("api")
        .from("v_hr_cv_batch_progress")
        .select(
          "batch_id, job_id, batch_file_count, batch_status, batch_created_at, batch_completed_at, " +
            "cv_id, display_name, size_bytes, parse_status, parse_error, created_at, parse_started_at",
        )
        .eq("batch_id", initialMeta.batchId)
        .returns<BatchProgressRow[]>();

      if (error || !data) return;
      const snap = rowsToBatchSnapshot(data);
      if (snap) {
        setMeta(snap.meta);
        setItems(snap.items);
      }
    } finally {
      setSyncing(false);
    }
  }, [initialMeta.batchId]);

  // Đăng ký Supabase Realtime cho app.cvs của đúng batch_id; mất kết nối tự chuyển polling và refetch khi reconnect.
  useEffect(() => {
    const supabase = createClient();
    let active = true;

    const channel = supabase
      .channel(`hr-batch-${initialMeta.batchId}`)
      .on(
        "postgres_changes",
        {
          event: "*",
          schema: "app",
          table: "cvs",
          filter: `batch_id=eq.${initialMeta.batchId}`,
        },
        (payload) => {
          if (!active) return;
          const row = payload.new as {
            id?: string;
            parse_status?: CvParseStatus;
            parse_error?: string | null;
            candidate_label?: string | null;
            original_name?: string | null;
            size_bytes?: number | null;
            created_at?: string | null;
          } | null;
          if (!row?.id || !row.parse_status) return;
          setItems((prev) =>
            mergeRealtimeCvUpdate(prev, {
              cvId: row.id!,
              status: row.parse_status!,
              parseError: row.parse_error ?? null,
              displayName: row.candidate_label || row.original_name || undefined,
              sizeBytes: row.size_bytes ?? undefined,
              createdAt: row.created_at ?? undefined,
            }),
          );
        },
      )
      .subscribe((status) => {
        if (!active) return;
        if (status === "SUBSCRIBED") {
          setLiveMode("realtime");
          // Reconnect / lần đầu kết nối: đồng bộ snapshot để không sót sự kiện nào khi đứt mạng
          void fetchSnapshot();
        } else if (status === "CHANNEL_ERROR" || status === "TIMED_OUT" || status === "CLOSED") {
          setLiveMode("polling");
        }
      });

    const timer = setInterval(() => {
      if (!active || isTerminalRef.current) return;
      void fetchSnapshot();
    }, POLL_MS);

    return () => {
      active = false;
      clearInterval(timer);
      void supabase.removeChannel(channel);
    };
  }, [initialMeta.batchId, fetchSnapshot]);

  async function retryCv(cvId: string) {
    setActionError(null);
    setRetryingIds((prev) => new Set(prev).add(cvId));
    try {
      const { error } = await createClient().schema("api").rpc("hr_retry_batch_cv", { p_cv_id: cvId });
      if (error) {
        setActionError(retryBatchCvErrorMessage(error));
        return;
      }
      setItems((prev) => mergeRealtimeCvUpdate(prev, { cvId, status: "queued", parseError: null }));
      // S6-D06: CV vừa đưa lại hàng đợi → báo worker chạy ngay (lỗi không chặn)
      const supabase = createClient();
      const token = (await supabase.auth.getSession()).data.session?.access_token;
      if (token) void requestCvParse(initialMeta.batchId, token);
    } finally {
      setRetryingIds((prev) => {
        const next = new Set(prev);
        next.delete(cvId);
        return next;
      });
    }
  }

  const failedItems = useMemo(() => items.filter((i) => i.status === "failed"), [items]);
  const visibleItems = useMemo(() => {
    if (tab === "in_progress") return items.filter((i) => i.status === "queued" || i.status === "parsing");
    if (tab === "parsed") return items.filter((i) => i.status === "parsed");
    if (tab === "failed") return failedItems;
    return items;
  }, [items, failedItems, tab]);

  const statusBadge = summary.derivedStatus;

  return (
    <div className="grid gap-6">
      {/* Thanh tiêu đề & điều hướng */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium">{jobTitle}</span>
          <span
            className={cn(
              "inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium",
              BATCH_STATUS_CLASS[statusBadge],
            )}
          >
            {BATCH_STATUS_LABEL[statusBadge]}
          </span>
          <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
            <Radio
              className={cn("size-3", liveMode === "realtime" ? "text-emerald-600" : "text-muted-foreground")}
              aria-hidden
            />
            {summary.isTerminal
              ? "Đã kết thúc"
              : liveMode === "realtime"
                ? "Cập nhật trực tiếp"
                : "Đang tự động đồng bộ"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {summary.parsed > 0 && (
            <Link
              href={`/hr/tin-tuyen-dung/${jobId}/ung-vien`}
              className={buttonVariants({ size: "sm" })}
            >
              Xem xếp hạng ({summary.parsed} CV) →
            </Link>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={syncing}
            onClick={() => void fetchSnapshot()}
          >
            <RefreshCw className={cn("size-3.5", syncing && "animate-spin")} aria-hidden />
            Làm mới
          </Button>
          <Link href={`/hr/tin-tuyen-dung/${jobId}/tai-cv`} className={buttonVariants({ variant: "outline", size: "sm" })}>
            Tải thêm lô CV
          </Link>
          <Link href={`/hr/tin-tuyen-dung/${jobId}`} className={buttonVariants({ variant: "ghost", size: "sm" })}>
            ← Về JD
          </Link>
        </div>
      </div>

      {/* Thanh tiến độ & 5 thẻ số liệu */}
      <section aria-label="Tổng quan tiến độ lô CV" className="grid gap-4 rounded-lg border p-4">
        <div className="grid gap-1.5">
          <div className="flex items-baseline justify-between gap-2 text-sm">
            <span className="font-medium">
              Tiến độ xử lý ({summary.processed}/{summary.total} tệp)
            </span>
            <span className="font-semibold tabular-nums">{summary.progressPct}%</span>
          </div>
          <div
            role="progressbar"
            aria-valuenow={summary.progressPct}
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-2.5 w-full overflow-hidden rounded-full bg-muted"
          >
            <div
              className={cn(
                "h-full rounded-full transition-all duration-300",
                statusBadge === "completed_with_errors"
                  ? "bg-amber-500"
                  : statusBadge === "completed"
                    ? "bg-emerald-600"
                    : "bg-primary",
              )}
              style={{ width: `${summary.progressPct}%` }}
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <CountCard label="Tổng số" value={summary.total} />
          <CountCard label="Đã xử lý" value={summary.processed} />
          <CountCard label="Đang xử lý" value={summary.inProgress} tone="info" />
          <CountCard label="Thành công" value={summary.parsed} tone="ok" />
          <CountCard label="Thất bại" value={summary.failed} tone={summary.failed > 0 ? "err" : "muted"} />
        </div>
      </section>

      {actionError && (
        <Alert variant="destructive">
          <XCircle aria-hidden />
          <AlertTitle>Chưa thể thử lại CV</AlertTitle>
          <AlertDescription>{actionError}</AlertDescription>
        </Alert>
      )}

      {/* Khối tóm tắt file lỗi riêng để HR xử lý nhanh */}
      {failedItems.length > 0 && (
        <section
          aria-label="Danh sách file xử lý thất bại"
          className="grid gap-3 rounded-lg border border-amber-300 bg-amber-50/70 p-4 dark:border-amber-800 dark:bg-amber-950/30"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-amber-950 dark:text-amber-100">
              <AlertTriangle className="size-4 shrink-0" aria-hidden />
              {failedItems.length} tệp xử lý thất bại
            </h2>
            <span className="text-xs text-amber-900/80 dark:text-amber-200/80">
              File lỗi không chặn các file hợp lệ còn lại trong lô.
            </span>
          </div>
          <ul className="grid gap-2 text-sm">
            {failedItems.map((item) => {
              const info = mapParseErrorVi(item.parseError);
              const busy = retryingIds.has(item.cvId);
              return (
                <li
                  key={item.cvId}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-md border bg-background px-3 py-2"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{item.displayName}</p>
                    <p className="text-xs text-destructive">{info.message}</p>
                    <p className="text-xs text-muted-foreground">{info.hint}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {info.retryable ? (
                      <Button
                        type="button"
                        variant="outline"
                        size="xs"
                        disabled={busy}
                        onClick={() => void retryCv(item.cvId)}
                      >
                        <RotateCw className={cn("size-3", busy && "animate-spin")} aria-hidden />
                        {busy ? "Đang gửi…" : "Thử lại"}
                      </Button>
                    ) : (
                      <Link
                        href={`/hr/tin-tuyen-dung/${jobId}/tai-cv`}
                        className={buttonVariants({ variant: "outline", size: "xs" })}
                      >
                        Tải file khác
                      </Link>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {/* Bảng chi tiết từng file */}
      <section aria-label="Danh sách từng CV trong lô" className="grid gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              { id: "all", label: "Tất cả", count: summary.total },
              { id: "in_progress", label: "Đang xử lý", count: summary.inProgress },
              { id: "parsed", label: "Thành công", count: summary.parsed },
              { id: "failed", label: "Thất bại", count: summary.failed },
            ] as const
          ).map((t) => (
            <Button
              key={t.id}
              type="button"
              size="sm"
              variant={tab === t.id ? "default" : "outline"}
              onClick={() => setTab(t.id)}
            >
              {t.label}
              <span className="ml-1 tabular-nums opacity-75">({t.count})</span>
            </Button>
          ))}
        </div>

        {visibleItems.length === 0 ? (
          <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
            Không có tệp nào trong mục này.
          </p>
        ) : (
          <ul className="grid divide-y rounded-lg border text-sm">
            {visibleItems.map((item) => {
              const errInfo = item.status === "failed" ? mapParseErrorVi(item.parseError) : null;
              const busy = retryingIds.has(item.cvId);
              return (
                <li key={item.cvId} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-2.5">
                  <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{item.displayName}</p>
                    {item.sizeBytes != null && (
                      <p className="text-xs text-muted-foreground">{formatBytes(item.sizeBytes)}</p>
                    )}
                    {errInfo && <p className="mt-0.5 text-xs text-destructive">{errInfo.message}</p>}
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusPill status={item.status} />
                    {item.status === "failed" && errInfo?.retryable && (
                      <Button
                        type="button"
                        variant="outline"
                        size="xs"
                        disabled={busy}
                        onClick={() => void retryCv(item.cvId)}
                      >
                        <RotateCw className={cn("size-3", busy && "animate-spin")} aria-hidden />
                        Thử lại
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}

function CountCard({
  label,
  value,
  tone = "muted",
}: {
  label: string;
  value: number;
  tone?: "muted" | "info" | "ok" | "err";
}) {
  return (
    <div className="grid gap-0.5 rounded-lg border bg-muted/20 p-3">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span
        className={cn(
          "text-xl font-semibold tabular-nums",
          tone === "ok" && "text-emerald-700 dark:text-emerald-300",
          tone === "err" && "text-destructive",
          tone === "info" && "text-blue-700 dark:text-blue-300",
        )}
      >
        {value}
      </span>
    </div>
  );
}

function StatusPill({ status }: { status: CvParseStatus }) {
  if (status === "parsed") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">
        <CheckCircle2 className="size-3" aria-hidden />
        {CV_STATUS_LABEL[status]}
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2 py-0.5 text-xs font-medium text-red-800 dark:bg-red-950 dark:text-red-200">
        <XCircle className="size-3" aria-hidden />
        {CV_STATUS_LABEL[status]}
      </span>
    );
  }
  if (status === "parsing") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-blue-100 px-2 py-0.5 text-xs font-medium text-blue-800 dark:bg-blue-950 dark:text-blue-200">
        <LoaderCircle className="size-3 animate-spin" aria-hidden />
        {CV_STATUS_LABEL[status]}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">
      <Clock className="size-3" aria-hidden />
      {CV_STATUS_LABEL[status]}
    </span>
  );
}
