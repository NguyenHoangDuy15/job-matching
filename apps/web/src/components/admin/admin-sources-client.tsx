"use client";

import {
  CheckCircle2,
  ExternalLink,
  History,
  LoaderCircle,
  Play,
  Power,
  RefreshCw,
  X,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { adminToggleSourceAction } from "@/app/actions/admin-sources";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  RUN_STATUS_CLASS,
  RUN_STATUS_LABEL,
  RUN_TYPE_LABEL,
  formatDateTimeVN,
  formatDuration,
  formatPct,
  type CrawlRunRow,
} from "@/lib/admin/crawl-runs";
import {
  METHOD_LABEL,
  nextPollDelayMs,
  type AdminSourceRow,
} from "@/lib/admin/sources";
import { cn } from "@/lib/utils";

// S7-T02 · US-31: Quản trị nguồn crawl, bật/tắt nguồn và kích hoạt "Chạy ngay" (GitHub Actions).

type ConfirmToggle = { source: AdminSourceRow; nextEnabled: boolean } | null;

export function AdminSourcesClient({
  sources,
  recentRuns,
  dispatchConfigured,
}: {
  sources: AdminSourceRow[];
  recentRuns: CrawlRunRow[];
  dispatchConfigured: boolean;
}) {
  const router = useRouter();
  const [confirmToggle, setConfirmToggle] = useState<ConfirmToggle>(null);
  const [busySourceId, setBusySourceId] = useState<number | null>(null);
  const [runningSourceId, setRunningSourceId] = useState<number | null>(null);
  const [notice, setNotice] = useState<{ text: string; workflowUrl?: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pollAttemptRef = useRef(0);

  const hasActiveRun =
    sources.some((s) => s.has_active_run) ||
    recentRuns.some((r) => r.status === "queued" || r.status === "running");

  // Tự động làm mới có backoff khi có lượt crawl đang queued/running
  useEffect(() => {
    if (!hasActiveRun) {
      pollAttemptRef.current = 0;
      return;
    }
    const delay = nextPollDelayMs(pollAttemptRef.current);
    const timer = setTimeout(() => {
      pollAttemptRef.current += 1;
      router.refresh();
    }, delay);
    return () => clearTimeout(timer);
  }, [hasActiveRun, recentRuns, sources, router]);

  async function submitToggle() {
    if (!confirmToggle || busySourceId !== null) return;
    const { source, nextEnabled } = confirmToggle;
    setBusySourceId(source.id);
    setError(null);
    setNotice(null);
    try {
      const res = await adminToggleSourceAction({
        sourceId: source.id,
        isEnabled: nextEnabled,
      });
      if (!res.ok) {
        setError(res.error);
        return;
      }
      setConfirmToggle(null);
      setNotice({ text: `${source.name}: ${res.message}` });
      router.refresh();
    } finally {
      setBusySourceId(null);
    }
  }

  async function handleRunNow(source: AdminSourceRow) {
    if (runningSourceId !== null || !source.is_enabled || source.has_active_run) return;
    setRunningSourceId(source.id);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/admin/sources/${source.id}/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      });
      const body = (await res.json().catch(() => null)) as {
        ok?: boolean;
        runId?: number;
        workflowUrl?: string;
        error?: string;
      } | null;

      if (!res.ok || !body?.ok) {
        setError(body?.error ?? "Chưa kích hoạt được lượt crawl, hãy thử lại.");
        router.refresh();
        return;
      }

      pollAttemptRef.current = 0;
      setNotice({
        text: `Đã tạo lượt crawl #${body.runId} cho ${source.name} (đang chờ GitHub Actions chạy).`,
        workflowUrl: body.workflowUrl,
      });
      router.refresh();
    } catch {
      setError("Không kết nối được tới máy chủ để kích hoạt crawl.");
    } finally {
      setRunningSourceId(null);
    }
  }

  return (
    <div className="grid gap-6">
      {!dispatchConfigured && (
        <Alert>
          <AlertDescription>
            Máy chủ web chưa cấu hình biến môi trường <code>GITHUB_DISPATCH_TOKEN</code> (Fine-grained PAT có
            quyền <code>actions:write</code>). Nút <strong>Chạy ngay</strong> sẽ trả lỗi 503 cho tới khi quản trị
            hệ thống thêm biến này.
          </AlertDescription>
        </Alert>
      )}

      {notice && (
        <Alert>
          <CheckCircle2 aria-hidden />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            <span>
              {notice.text}{" "}
              {notice.workflowUrl && (
                <a
                  href={notice.workflowUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-medium underline underline-offset-4"
                >
                  Mở GitHub Actions
                  <ExternalLink className="size-3" aria-hidden />
                </a>
              )}
            </span>
            <button
              type="button"
              onClick={() => setNotice(null)}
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

      {/* Bảng cấu hình nguồn crawl */}
      <section aria-label="Danh sách nguồn thu thập" className="grid gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Nguồn thu thập ({sources.length})</h2>
          <Button type="button" variant="ghost" size="xs" onClick={() => router.refresh()}>
            <RefreshCw className={cn("size-3.5", hasActiveRun && "animate-spin")} aria-hidden />
            {hasActiveRun ? "Đang theo dõi lượt chạy…" : "Làm mới"}
          </Button>
        </div>

        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full min-w-[960px] text-sm">
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Nguồn</th>
                <th className="px-3 py-2 font-medium">Trạng thái</th>
                <th className="px-3 py-2 font-medium">Lần chạy gần nhất</th>
                <th className="px-3 py-2 text-right font-medium">Tin lần cuối</th>
                <th className="px-3 py-2 text-right font-medium">Tỉ lệ lỗi 7 ngày</th>
                <th className="px-3 py-2 text-right font-medium">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((s) => {
                const toggling = busySourceId === s.id;
                const triggering = runningSourceId === s.id;
                const canRun = s.is_enabled && !s.has_active_run && !triggering;
                return (
                  <tr key={s.id} className="border-t align-top">
                    <td className="px-3 py-2.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-medium">{s.name}</span>
                        <code className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">
                          {s.code}
                        </code>
                        <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">
                          {METHOD_LABEL[s.method] ?? s.method}
                        </span>
                      </div>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        Giới hạn tốc độ: {(s.rate_limit_ms / 1000).toLocaleString("vi-VN")}s/req
                        {s.tos_note ? ` · ${s.tos_note}` : ""}
                      </p>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <span
                        className={cn(
                          "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                          s.is_enabled
                            ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200"
                            : "bg-muted text-muted-foreground",
                        )}
                      >
                        {s.is_enabled ? "Đang bật" : "Đã tắt"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      {s.last_run_status ? (
                        <div className="grid gap-0.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className={cn(
                                "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                                RUN_STATUS_CLASS[s.last_run_status],
                              )}
                            >
                              {RUN_STATUS_LABEL[s.last_run_status] ?? s.last_run_status}
                            </span>
                            {s.last_run_type && (
                              <span className="text-xs text-muted-foreground">
                                {RUN_TYPE_LABEL[s.last_run_type] ?? s.last_run_type}
                              </span>
                            )}
                          </div>
                          <span className="text-xs tabular-nums text-muted-foreground">
                            {formatDateTimeVN(s.last_run_started_at)}
                            {s.last_run_id ? ` · #${s.last_run_id}` : ""}
                          </span>
                        </div>
                      ) : (
                        <span className="text-xs text-muted-foreground">Chưa có lượt chạy</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right text-xs tabular-nums whitespace-nowrap">
                      {s.last_run_id ? (
                        <div>
                          <div className="font-medium text-foreground">
                            +{s.last_items_new ?? 0} mới / {s.last_items_seen ?? 0} thấy
                          </div>
                          <div className="text-muted-foreground">
                            {s.last_items_updated ?? 0} cập nhật · {s.last_items_closed ?? 0} đóng
                          </div>
                        </div>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right text-xs tabular-nums whitespace-nowrap">
                      {s.runs_7d > 0 ? (
                        <div>
                          <div
                            className={cn(
                              "font-medium",
                              s.failed_runs_7d > 0 && "text-red-600 dark:text-red-400",
                            )}
                          >
                            {formatPct(s.error_rate_7d)}
                          </div>
                          <div className="text-muted-foreground">
                            {s.failed_runs_7d}/{s.runs_7d} lỗi
                          </div>
                        </div>
                      ) : (
                        <span className="text-muted-foreground">0 lượt</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right whitespace-nowrap">
                      <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                        <Button
                          type="button"
                          size="xs"
                          disabled={!canRun}
                          title={
                            !s.is_enabled
                              ? "Hãy bật nguồn trước khi chạy"
                              : s.has_active_run
                                ? "Nguồn đang có lượt crawl chờ hoặc đang chạy"
                                : "Tạo crawl_run mới và kích hoạt workflow crawl-daily.yml"
                          }
                          onClick={() => void handleRunNow(s)}
                        >
                          {triggering ? (
                            <LoaderCircle className="size-3 animate-spin" aria-hidden />
                          ) : (
                            <Play className="size-3" aria-hidden />
                          )}
                          {triggering ? "Đang gửi…" : s.has_active_run ? "Đang chạy" : "Chạy ngay"}
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          size="xs"
                          disabled={toggling}
                          onClick={() => setConfirmToggle({ source: s, nextEnabled: !s.is_enabled })}
                        >
                          <Power className="size-3" aria-hidden />
                          {s.is_enabled ? "Tắt" : "Bật"}
                        </Button>
                        <Link
                          href={`/admin/crawl-runs?source=${encodeURIComponent(s.code)}`}
                          className={buttonVariants({ variant: "ghost", size: "xs" })}
                        >
                          <History className="size-3" aria-hidden />
                          Lịch sử
                        </Link>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Lịch sử 20 lượt chạy gần nhất */}
      <section aria-label="20 lượt crawl gần nhất" className="grid gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">20 lượt chạy gần nhất</h2>
          <Link href="/admin/crawl-runs" className={buttonVariants({ variant: "outline", size: "xs" })}>
            Xem toàn bộ lịch sử crawl →
          </Link>
        </div>

        {recentRuns.length === 0 ? (
          <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
            Chưa có lượt crawl nào được ghi nhận.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full min-w-[780px] text-sm">
              <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">#</th>
                  <th className="px-3 py-2 font-medium">Nguồn</th>
                  <th className="px-3 py-2 font-medium">Loại</th>
                  <th className="px-3 py-2 font-medium">Trạng thái</th>
                  <th className="px-3 py-2 font-medium">Bắt đầu</th>
                  <th className="px-3 py-2 font-medium">Thời lượng</th>
                  <th className="px-3 py-2 text-right font-medium">Mới / Cập nhật / Đóng</th>
                  <th className="px-3 py-2 text-right font-medium">Chi tiết</th>
                </tr>
              </thead>
              <tbody>
                {recentRuns.map((r) => (
                  <tr key={r.id} className="border-t">
                    <td className="px-3 py-2 tabular-nums text-xs text-muted-foreground">#{r.id}</td>
                    <td className="px-3 py-2 font-medium">{r.source_name}</td>
                    <td className="px-3 py-2 text-xs">{RUN_TYPE_LABEL[r.run_type] ?? r.run_type}</td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <span
                        className={cn(
                          "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                          RUN_STATUS_CLASS[r.status],
                        )}
                      >
                        {RUN_STATUS_LABEL[r.status] ?? r.status}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-xs whitespace-nowrap tabular-nums">
                      {formatDateTimeVN(r.started_at)}
                    </td>
                    <td className="px-3 py-2 text-xs whitespace-nowrap tabular-nums">
                      {r.status === "queued" ? "Đang chờ runner" : formatDuration(r.duration_s)}
                    </td>
                    <td className="px-3 py-2 text-right text-xs tabular-nums">
                      {r.items_new ?? 0} / {r.items_updated ?? 0} / {r.items_closed ?? 0}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <Link
                        href={`/admin/crawl-runs?source=${encodeURIComponent(r.source_code)}&run=${r.id}`}
                        className="text-xs font-medium underline underline-offset-4"
                      >
                        Xem
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Hộp xác nhận bật/tắt nguồn */}
      {confirmToggle && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="dialog-toggle-source"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <div className="grid w-full max-w-md gap-4 rounded-lg border bg-background p-5 shadow-lg">
            <h2 id="dialog-toggle-source" className="font-semibold">
              {confirmToggle.nextEnabled ? "Bật nguồn thu thập" : "Tắt nguồn thu thập"}:{" "}
              {confirmToggle.source.name}
            </h2>
            <p className="text-sm text-muted-foreground">
              {confirmToggle.nextEnabled
                ? "Nguồn sẽ được phép chạy trong lịch hằng ngày và nút Chạy ngay."
                : "Các lượt crawl kế tiếp (theo lịch hoặc chạy tay) sẽ bỏ qua nguồn này. Lượt đang chạy (nếu có) vẫn hoàn tất bình thường."}
            </p>
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={busySourceId !== null}
                onClick={() => setConfirmToggle(null)}
              >
                Hủy
              </Button>
              <Button
                type="button"
                size="sm"
                variant={confirmToggle.nextEnabled ? "default" : "destructive"}
                disabled={busySourceId !== null}
                onClick={() => void submitToggle()}
              >
                {busySourceId !== null && <LoaderCircle className="animate-spin" aria-hidden />}
                {confirmToggle.nextEnabled ? "Xác nhận bật" : "Xác nhận tắt"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
