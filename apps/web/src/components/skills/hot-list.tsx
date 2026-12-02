import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import Link from "next/link";
import { hotHref, type HotParams, type SkillWeekRow } from "@/lib/skill-hot";
import { deltaText, shareText, trendInfo } from "@/lib/skill-trends";
import { cn } from "@/lib/utils";

/**
 * Top kỹ năng theo Share (S6-H05): thanh ngang xếp hạng, một màu, thanh mảnh, số ở đầu thanh.
 * Nhãn xu hướng có chữ + biểu tượng (không chỉ màu). Bấm tên để vẽ xu hướng kỹ năng đó.
 * Rê chuột: khoảng tin cậy Wilson 95% và số tin.
 */
export function HotList({
  rows,
  params,
  selected,
}: {
  rows: SkillWeekRow[];
  /** Lựa chọn gốc trên URL: link chọn kỹ năng giữ nguyên các lựa chọn khác. */
  params: HotParams;
  selected: string | null;
}) {
  const max = Math.max(...rows.map((r) => r.share), 0.01);
  return (
    <ol className="grid gap-1" aria-label="Kỹ năng theo tỉ lệ tin yêu cầu">
      {rows.map((r, i) => {
        const t = trendInfo(r.trend_label);
        const delta = deltaText(r.delta_share);
        const Icon = t.tone === "up" ? ArrowUpRight : t.tone === "down" ? ArrowDownRight : Minus;
        const active = r.skill_id === selected;
        return (
          <li
            key={r.skill_id}
            className={cn("grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-2 rounded-md px-2 py-1.5 text-sm", active && "bg-muted/50 ring-1 ring-border")}
          >
            <span className="pt-0.5 text-right text-xs tabular-nums text-muted-foreground">{i + 1}</span>
            <div className="grid min-w-0 gap-1">
              <div className="flex items-baseline justify-between gap-3">
                <Link
                  href={hotHref({ ...params, skill: r.skill_id })}
                  scroll={false}
                  aria-current={active || undefined}
                  className="truncate font-medium hover:underline"
                  title={r.category ? `${r.skill} · ${r.category}` : r.skill}
                >
                  {r.skill}
                </Link>
                <span className="shrink-0 font-semibold tabular-nums">{shareText(r.share)}</span>
              </div>
              <div
                className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs"
                title={`${r.volume.toLocaleString("vi-VN")} / ${r.n_open.toLocaleString("vi-VN")} tin · khoảng tin cậy 95%: ${shareText(r.ci_low)} – ${shareText(r.ci_high)}`}
              >
                <span className="h-2 min-w-16 flex-1 overflow-hidden rounded-full bg-muted" aria-hidden>
                  <span className="block h-full rounded-full bg-primary" style={{ width: `${(r.share / max) * 100}%` }} />
                </span>
                <span className="tabular-nums text-muted-foreground">{r.volume.toLocaleString("vi-VN")} tin</span>
                <span
                  title={t.hint}
                  className={cn(
                    "inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-1.5 leading-5",
                    t.tone === "up" && "border-emerald-600/50 text-emerald-700 dark:text-emerald-400",
                    t.tone === "down" && "border-destructive/50 text-destructive",
                    t.tone === "neutral" && "text-muted-foreground",
                  )}
                >
                  <Icon className="size-3" aria-hidden />
                  {t.label}
                </span>
                {delta && <span className="whitespace-nowrap tabular-nums text-muted-foreground">{delta}</span>}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
