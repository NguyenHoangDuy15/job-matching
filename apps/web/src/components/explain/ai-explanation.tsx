"use client";

import { Flag, RotateCw, Sparkles } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  explanationHeadings,
  FEEDBACK_MAX,
  reportExplanation,
  requestExplanation,
  sourceLabel,
  type ExplainAuth,
  type Explanation,
  type ExplainOutcome,
} from "@/lib/explain";
import { createClient } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; data: Explanation }
  | { kind: "error"; message: string; retry: boolean };

function toState(out: ExplainOutcome): State {
  return out.ok ? { kind: "done", data: out.data } : { kind: "error", message: out.message, retry: out.retry };
}

/**
 * Giải thích AI cho một dòng kết quả đã lưu (S7-D03 · US-30 · docs/api/explain.md).
 * - `auto`: tự tải khi hiện (Chấm 1 JD, chi tiết ứng viên HR). Không `auto`: nút "Vì sao hợp?" (thẻ Top N,
 *   để 20 thẻ không cùng gọi AI một lúc).
 * - `requestId` null (API chưa lưu lượt chấm) hoặc `sample` (dữ liệu mẫu): không hiện gì.
 * Người đọc (người tìm việc / nhà tuyển dụng) do API quyết định theo loại kết quả.
 */
export function AiExplanation({
  requestId,
  rank,
  auto = false,
  sample = false,
  className,
}: {
  requestId: number | null | undefined;
  rank: number;
  auto?: boolean;
  sample?: boolean;
  className?: string;
}) {
  const [state, setState] = useState<State>({ kind: auto ? "loading" : "idle" });
  const ctrl = useRef<AbortController | null>(null);
  const enabled = requestId != null && requestId > 0 && !sample;

  const fetchOne = useCallback(
    (signal: AbortSignal) => requestExplanation(requestId ?? 0, rank, browserExplainAuth(), { signal }),
    [requestId, rank],
  );

  /** Bấm "Vì sao hợp?" / "Thử lại". */
  const load = useCallback(() => {
    if (!enabled) return;
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    setState({ kind: "loading" });
    fetchOne(c.signal).then((out) => {
      if (!c.signal.aborted) setState(toState(out));
    });
  }, [enabled, fetchOne]);

  // Tự tải (auto): trạng thái ban đầu đã là "loading", chỉ đặt kết quả khi API trả về.
  useEffect(() => {
    if (!auto || !enabled) return;
    const c = new AbortController();
    ctrl.current = c;
    fetchOne(c.signal).then((out) => {
      if (!c.signal.aborted) setState(toState(out));
    });
    return () => c.abort();
  }, [auto, enabled, fetchOne]);

  if (!enabled) return null;

  if (state.kind === "idle") {
    return (
      <div className={className}>
        <Button type="button" variant="outline" size="sm" onClick={load}>
          <Sparkles aria-hidden="true" />
          Vì sao hợp?
        </Button>
      </div>
    );
  }

  return (
    <section
      aria-label="Giải thích bằng AI"
      aria-busy={state.kind === "loading"}
      className={cn("grid gap-2 rounded-lg border border-sky-200 bg-sky-50/60 p-3 text-sm dark:border-sky-900 dark:bg-sky-950/30", className)}
    >
      <div aria-live="polite" className="grid gap-2">
        {state.kind === "loading" && (
          <>
            <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Sparkles aria-hidden="true" className="size-3.5 animate-pulse" />
              Đang viết giải thích từ bảng kỹ năng…
            </p>
            <div className="h-3.5 w-11/12 animate-pulse rounded bg-muted" />
            <div className="h-3.5 w-3/4 animate-pulse rounded bg-muted" />
          </>
        )}
        {state.kind === "error" && (
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-sm text-muted-foreground">{state.message}</p>
            {state.retry && (
              <Button type="button" variant="ghost" size="sm" onClick={load}>
                <RotateCw aria-hidden="true" />
                Thử lại
              </Button>
            )}
          </div>
        )}
        {state.kind === "done" && <ExplanationBody data={state.data} onRetry={load} />}
      </div>
    </section>
  );
}

function ExplanationBody({ data, onRetry }: { data: Explanation; onRetry: () => void }) {
  const h = explanationHeadings(data.audience);
  return (
    <>
      <div className="grid gap-0.5">
        <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-sky-800 dark:text-sky-300">
          <Sparkles aria-hidden="true" className="size-3.5" />
          {h.fit}
        </h4>
        <p className="leading-relaxed">{data.fit}</p>
      </div>
      <div className="grid gap-0.5">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-sky-800 dark:text-sky-300">{h.improve}</h4>
        <p className="leading-relaxed">{data.improve}</p>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <p className="text-xs text-muted-foreground">
          {sourceLabel(data)}
          {data.source === "template" && data.reason === "busy" && (
            <button type="button" onClick={onRetry} className="ml-1 font-medium text-foreground underline underline-offset-2">
              Thử lại
            </button>
          )}
        </p>
        <ReportWrong data={data} />
      </div>
    </>
  );
}

/** "Giải thích này sai": mở ô góp ý (tùy chọn) → gửi RPC api.report_explanation. */
function ReportWrong({ data }: { data: Explanation }) {
  const [open, setOpen] = useState(false);
  const [comment, setComment] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "sent" | "updated" | "error">("idle");
  const [error, setError] = useState("");
  const fieldId = useId();

  async function send() {
    setStatus("sending");
    const supabase = createClient();
    const r = await reportExplanation((fn, args) => supabase.schema("api").rpc(fn, args), data, comment);
    if (r.ok) {
      setStatus(r.status === "updated" ? "updated" : "sent");
      setOpen(false);
    } else {
      setStatus("error");
      setError(r.message);
    }
  }

  if (status === "sent" || status === "updated") {
    return (
      <p role="status" className="text-xs text-muted-foreground">
        {status === "updated" ? "Đã cập nhật phản hồi, cảm ơn bạn." : "Đã ghi nhận, cảm ơn bạn. Nhóm sẽ dùng phản hồi này để sửa."}
      </p>
    );
  }
  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex items-center gap-1 text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline"
      >
        <Flag aria-hidden="true" className="size-3" />
        Giải thích này sai
      </button>
    );
  }
  return (
    <form
      className="grid w-full gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      <label htmlFor={fieldId} className="text-xs font-medium">
        Sai ở đâu? (không bắt buộc)
      </label>
      <textarea
        id={fieldId}
        value={comment}
        maxLength={FEEDBACK_MAX}
        rows={2}
        onChange={(e) => setComment(e.target.value)}
        placeholder="Ví dụ: tôi có dùng Spark ở dự án X nhưng giải thích nói CV chưa thể hiện"
        className="w-full rounded-md border bg-background px-2 py-1.5 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={status === "sending"}>
          {status === "sending" ? "Đang gửi…" : "Gửi phản hồi"}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Hủy
        </Button>
        <span className="text-xs text-muted-foreground">
          {comment.length}/{FEEDBACK_MAX}
        </span>
        {status === "error" && (
          <span role="alert" className="text-xs text-destructive">
            {error}
          </span>
        )}
      </div>
    </form>
  );
}

/** JWT phiên đăng nhập trên trình duyệt (như browserAuth của Việc phù hợp; tách riêng để tránh import vòng). */
function browserExplainAuth(): ExplainAuth {
  const supabase = createClient();
  return {
    token: async () => (await supabase.auth.getSession()).data.session?.access_token ?? null,
    refresh: async () => (await supabase.auth.refreshSession()).data.session?.access_token ?? null,
  };
}
