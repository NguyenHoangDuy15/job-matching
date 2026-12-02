"use client";

import { LoaderCircle, ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { setHrCvKeepAction } from "@/app/actions/hr";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { formatRetentionDate } from "@/lib/hr/candidate-detail";
import { cn } from "@/lib/utils";

// S6-T08: HR bật/tắt keep = true để giữ lại CV không bị xóa tự động sau 30 ngày.

export function HrCvKeepToggle({
  jobId,
  cvId,
  initialKeep,
  deleteAfter,
}: {
  jobId: number;
  cvId: string;
  initialKeep: boolean;
  deleteAfter: string | null;
}) {
  const router = useRouter();
  const [keep, setKeep] = useState(initialKeep);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const formattedDate = formatRetentionDate(deleteAfter);

  async function handleToggle(nextKeep: boolean) {
    if (saving) return;
    setSaving(true);
    setError(null);
    setKeep(nextKeep);
    try {
      const res = await setHrCvKeepAction({ jobId, cvId, keep: nextKeep });
      if (!res.ok) {
        setKeep(!nextKeep);
        setError(res.error);
        return;
      }
      setKeep(res.keep);
      router.refresh();
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="grid gap-2 rounded-md border bg-muted/20 p-3">
      <label className="flex cursor-pointer items-start gap-2.5 text-xs">
        <input
          type="checkbox"
          checked={keep}
          disabled={saving}
          onChange={(e) => void handleToggle(e.target.checked)}
          className="mt-0.5 size-4 rounded border-input accent-primary disabled:opacity-60"
        />
        <span className="grid min-w-0 flex-1 gap-0.5">
          <span className="flex flex-wrap items-center gap-1.5 font-medium text-foreground">
            <ShieldCheck
              className={cn("size-3.5 shrink-0", keep ? "text-emerald-600 dark:text-emerald-400" : "text-muted-foreground")}
              aria-hidden
            />
            Giữ lại CV (không tự xóa sau 30 ngày)
            {saving && <LoaderCircle className="size-3 animate-spin text-muted-foreground" aria-hidden />}
          </span>
          <span className="text-muted-foreground">
            {keep
              ? "Đang giữ lại: hệ thống sẽ không tự xóa file gốc và hồ sơ CV này khi quá hạn."
              : formattedDate
                ? `Mặc định tự xóa cả file Storage và dữ liệu sau ngày ${formattedDate}.`
                : "Mặc định tự xóa cả file Storage và dữ liệu theo chính sách lưu trữ 30 ngày."}
          </span>
        </span>
      </label>

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
    </div>
  );
}
