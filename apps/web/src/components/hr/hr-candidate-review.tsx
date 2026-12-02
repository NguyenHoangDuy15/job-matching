"use client";

import { CheckCircle2, LoaderCircle, Save } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { reviewHrCandidateAction } from "@/app/actions/hr";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { formatDateTimeVN } from "@/lib/admin/crawl-runs";
import {
  REVIEW_STATUS_CLASS,
  REVIEW_STATUS_LABEL,
  type ReviewStatus,
} from "@/lib/hr/hr-rank";
import { MAX_REVIEW_NOTE, REVIEW_STATUSES } from "@/lib/hr/shortlist-export";
import { cn } from "@/lib/utils";

// S6-T06 · US-26: Form cập nhật trạng thái Mới / Shortlist / Loại và ghi chú nội bộ cho HR.
// Ghi chú là văn bản thuần (tối đa 1000 ký tự). Hệ thống không tự loại và không tự gửi email ứng viên.

export function HrCandidateReview({
  jobId,
  cvId,
  initialStatus,
  initialNote,
  initialUpdatedAt,
}: {
  jobId: number;
  cvId: string;
  initialStatus: ReviewStatus;
  initialNote: string | null;
  initialUpdatedAt: string | null;
}) {
  const router = useRouter();
  const [status, setStatus] = useState<ReviewStatus>(initialStatus);
  const [note, setNote] = useState(initialNote ?? "");
  const [savedStatus, setSavedStatus] = useState<ReviewStatus>(initialStatus);
  const [savedNote, setSavedNote] = useState(initialNote ?? "");
  const [updatedAt, setUpdatedAt] = useState<string | null>(initialUpdatedAt);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState(false);

  const trimmedNote = note.trim();
  const dirty = status !== savedStatus || trimmedNote !== savedNote.trim();
  const overLimit = trimmedNote.length > MAX_REVIEW_NOTE;

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (overLimit || saving) return;
    setSaving(true);
    setError(null);
    setSavedNotice(false);
    try {
      const res = await reviewHrCandidateAction({
        jobId,
        cvId,
        status,
        note,
      });
      if (!res.ok) {
        setError(res.error);
        return;
      }
      setStatus(res.status);
      setNote(res.note ?? "");
      setSavedStatus(res.status);
      setSavedNote(res.note ?? "");
      setUpdatedAt(res.updatedAt);
      setSavedNotice(true);
      router.refresh();
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-label="Đánh giá ứng viên và ghi chú HR" className="grid gap-3 rounded-lg border p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">Đánh giá &amp; ghi chú nội bộ</h2>
        {updatedAt && (
          <span className="text-xs text-muted-foreground">
            Cập nhật lúc {formatDateTimeVN(updatedAt)}
          </span>
        )}
      </div>

      <form onSubmit={(e) => void handleSave(e)} className="grid gap-3">
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Trạng thái đánh giá">
          {REVIEW_STATUSES.map((st) => {
            const active = status === st;
            return (
              <button
                key={st}
                type="button"
                aria-pressed={active}
                disabled={saving}
                onClick={() => {
                  setStatus(st);
                  setSavedNotice(false);
                }}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs font-medium transition-colors",
                  active
                    ? cn(REVIEW_STATUS_CLASS[st], "border-current ring-2 ring-current/25")
                    : "border-input bg-background text-muted-foreground hover:bg-muted",
                )}
              >
                {REVIEW_STATUS_LABEL[st]}
              </button>
            );
          })}
        </div>

        <label className="grid gap-1 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium text-foreground">Ghi chú HR (văn bản thuần)</span>
            <span
              className={cn(
                "tabular-nums",
                overLimit ? "font-medium text-destructive" : "text-muted-foreground",
              )}
            >
              {trimmedNote.length} / {MAX_REVIEW_NOTE}
            </span>
          </div>
          <textarea
            value={note}
            onChange={(e) => {
              setNote(e.target.value);
              setSavedNotice(false);
            }}
            rows={3}
            maxLength={MAX_REVIEW_NOTE + 50}
            disabled={saving}
            placeholder="Ví dụ: Kinh nghiệm Python/FastAPI tốt, hẹn phỏng vấn kỹ thuật vòng 1..."
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground shadow-xs placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
          />
        </label>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">
            Hệ thống không tự loại ứng viên và không tự gửi email khi đổi trạng thái.
          </p>
          <div className="flex items-center gap-2">
            {savedNotice && !dirty && (
              <span className="flex items-center gap-1 text-xs text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="size-3.5" aria-hidden />
                Đã lưu
              </span>
            )}
            <Button type="submit" size="sm" disabled={saving || overLimit || !dirty}>
              {saving ? <LoaderCircle className="animate-spin" aria-hidden /> : <Save aria-hidden />}
              {saving ? "Đang lưu…" : "Lưu đánh giá"}
            </Button>
          </div>
        </div>
      </form>
    </section>
  );
}
