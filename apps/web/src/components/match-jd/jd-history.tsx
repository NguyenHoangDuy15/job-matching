import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { numberVi } from "@/lib/match";
import { scoredAtText } from "@/lib/match-single";
import { historyTag, historyTitle, type SingleHistoryRow } from "@/lib/match-single-saved";
import { cn } from "@/lib/utils";

/**
 * "10 lần chấm gần nhất" dưới form Chấm độ khớp (S5-H05 · wireframe_match_jd màn 5).
 * `rows` = api.v_my_single_history; null = view chưa có (migration 0027 chưa chạy) hoặc đọc lỗi: ẩn mục.
 * `cvLabels`: id CV → tên hiện (★ CV chính).
 */
export function JdHistory({ rows, cvLabels }: { rows: SingleHistoryRow[] | null; cvLabels: Record<string, string> }) {
  if (rows == null) return null;
  return (
    <section aria-labelledby="jd-history-title" className="grid gap-3">
      <h2 id="jd-history-title" className="text-lg font-semibold">
        10 lần chấm gần nhất
      </h2>
      {rows.length === 0 ? (
        <p className="rounded-lg border-2 border-dashed p-6 text-center text-sm text-muted-foreground">
          Chưa có lần chấm nào. Mỗi lần chấm được lưu lại để bạn mở xem lại ở đây.
        </p>
      ) : (
        <>
          <ul className="divide-y rounded-lg border text-sm">
            {rows.map((h) => {
              const tag = historyTag(h);
              const cv = h.cv_id ? cvLabels[h.cv_id] : undefined;
              return (
                <li
                  key={h.id}
                  className="grid gap-x-4 gap-y-1 p-3 sm:grid-cols-[6.5rem_minmax(0,1fr)_minmax(0,12rem)_4rem_auto] sm:items-center"
                >
                  <span className="tabular-nums text-muted-foreground">{scoredAtText(h.created_at)}</span>
                  <span className="flex min-w-0 flex-wrap items-center gap-2">
                    <span className="truncate font-medium" title={historyTitle(h)}>
                      {historyTitle(h)}
                    </span>
                    {h.company_name && <span className="truncate text-xs text-muted-foreground">{h.company_name}</span>}
                    {tag && (
                      <span
                        className={cn(
                          "rounded border px-1.5 text-xs",
                          tag === "Đã đóng" ? "border-muted-foreground/60 text-muted-foreground" : "bg-muted",
                        )}
                      >
                        {tag}
                      </span>
                    )}
                  </span>
                  <span className="truncate text-xs text-muted-foreground" title={cv}>
                    {cv ?? "CV đã xóa"}
                  </span>
                  <b className="tabular-nums">{numberVi(Number(h.score_h), 1)}</b>
                  <Link href={`/cham-do-khop/${h.id}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
                    Mở lại
                  </Link>
                </li>
              );
            })}
          </ul>
          <p className="text-xs text-muted-foreground">
            Mở lại hiện đúng kết quả lúc chấm (điểm, 4 thành phần, bảng kỹ năng), có nút Chấm lại để chấm với kho tin và
            hồ sơ hiện tại.
          </p>
        </>
      )}
    </section>
  );
}
