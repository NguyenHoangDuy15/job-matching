"use client";

import { RotateCw } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { JdReport } from "@/components/match-jd/jd-report";
import { SkillGapTable } from "@/components/match-jd/skill-gap-table";
import { browserAuth, MatchErrorBox } from "@/components/match/match-results";
import { Button, buttonVariants } from "@/components/ui/button";
import { jdHref, type JdInput } from "@/lib/match-jd";
import type { MatchError } from "@/lib/match-errors";
import { scoredAtText, type SingleMatchResponse } from "@/lib/match-single";
import { fetchSingleMatch } from "@/lib/match-single-source";

/**
 * Trang mở lại một lượt Chấm độ khớp (S5-H05 · wireframe_match_jd màn 5): đúng kết quả lúc chấm + nút
 * Chấm lại (chấm cùng tin / cùng JD đã dán với cùng CV, theo kho tin và hồ sơ hiện tại, rồi mở kết quả mới).
 */
export function SavedResult({
  data,
  cvLabel,
  cvConfirmed,
  saved,
  jdText,
}: {
  data: SingleMatchResponse;
  cvLabel: string;
  cvConfirmed: boolean;
  saved: boolean;
  /** Nội dung JD đã dán (chỉ với JD dán / tải lên). */
  jdText: string | null;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MatchError | null>(null);

  const isJob = data.job.origin === "crawled" && data.job.public_id != null;
  const input: JdInput | null = isJob
    ? { kind: "job", publicId: data.job.public_id as string, title: data.job.title }
    : jdText
      ? { kind: "text", text: jdText }
      : null;

  async function rescore() {
    if (!input) return;
    setBusy(true);
    setError(null);
    const out = await fetchSingleMatch(data.cv_id, input, { cvConfirmed, auth: browserAuth() }).catch(() => null);
    setBusy(false);
    if (!out) return;
    if (!out.ok) return setError(out.error);
    if (out.data.request_id) router.push(`/cham-do-khop/${out.data.request_id}`);
    else router.push(jdHref({ tab: isJob ? "tin" : "van-ban", jobId: isJob ? data.job.public_id : null, cvId: data.cv_id }));
  }

  /** Chấm với CV khác / JD khác: về trang Chấm độ khớp; tin trên JobMatch thì chọn sẵn tin. */
  const backHref = (keepCv: boolean) =>
    jdHref({ tab: isJob ? "tin" : "van-ban", jobId: isJob ? data.job.public_id : null, cvId: keepCv ? data.cv_id : null });

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-dashed px-3 py-2 text-sm">
        <span>
          Kết quả lúc <b>{scoredAtText(data.scored_at)}</b>. Kho tin và hồ sơ của bạn có thể đã đổi từ lúc đó.
        </span>
        {input && (
          <Button type="button" size="sm" onClick={rescore} disabled={busy} className="sm:ml-auto">
            <RotateCw aria-hidden className={busy ? "animate-spin" : undefined} />
            {busy ? "Đang chấm lại…" : "Chấm lại"}
          </Button>
        )}
        <Link href="/cham-do-khop" className={buttonVariants({ variant: "outline", size: "sm" })}>
          Về Chấm độ khớp
        </Link>
      </div>

      {error && <MatchErrorBox error={error} onRetry={rescore} />}

      <JdReport
        data={data}
        sample={false}
        elapsedMs={data.latency_ms}
        cvLabel={cvLabel}
        saved={saved}
        onOtherCv={() => router.push(backHref(false))}
        onOtherJd={() => router.push("/cham-do-khop")}
      />
      <SkillGapTable gap={data.gap} cvId={data.cv_id} />

      {jdText && (
        <details className="rounded-lg border p-3 text-sm">
          <summary className="cursor-pointer font-medium">Nội dung JD bạn đã dán</summary>
          <p className="mt-2 text-xs text-muted-foreground">Chỉ bạn xem được, không đăng lên trang Việc làm.</p>
          <div className="mt-2 max-h-80 overflow-y-auto whitespace-pre-line text-muted-foreground">{jdText}</div>
        </details>
      )}
    </div>
  );
}
