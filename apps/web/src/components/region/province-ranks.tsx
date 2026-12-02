import Link from "next/link";
import { regionHref, TOP_PROVINCES, type RegionParams, type RegionRow } from "@/lib/region-salary";
import { cn } from "@/lib/utils";

/**
 * Số tin đang mở theo tỉnh (S7-H02 · wireframe S6-H09 màn 1): thanh ngang xếp hạng, một màu, số ở cuối dòng.
 * 6 tỉnh đầu hiện sẵn, còn lại gom vào một dòng mở được (<details>, dùng được bằng bàn phím).
 * Bấm tên tỉnh để xem chi tiết theo nhóm nghề.
 */
export function ProvinceRanks({
  rows,
  params,
  emptyCount,
  familyName,
}: {
  rows: RegionRow[];
  params: RegionParams;
  /** Số tỉnh không có tin (không hiện trong danh sách). */
  emptyCount: number;
  /** null = mọi nhóm nghề. */
  familyName: string | null;
}) {
  const max = Math.max(...rows.map((r) => r.n_open), 1);
  const head = rows.slice(0, TOP_PROVINCES);
  const rest = rows.slice(TOP_PROVINCES);
  const restTotal = rest.reduce((s, r) => s + r.n_open, 0);

  const item = (r: RegionRow, i: number) => {
    const active = r.province_code === params.province;
    return (
      <li
        key={r.province_code}
        className={cn("grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-2 rounded-md px-2 py-1 text-sm", active && "bg-muted/50 ring-1 ring-border")}
      >
        <span className="pt-0.5 text-right text-xs tabular-nums text-muted-foreground">{i + 1}</span>
        <div className="grid min-w-0 gap-1">
          <div className="flex items-baseline justify-between gap-3">
            <Link
              href={`${regionHref({ ...params, province: r.province_code })}#chi-tiet-tinh`}
              aria-current={active || undefined}
              className="truncate font-medium hover:underline"
            >
              {r.province}
            </Link>
            <span className="shrink-0 tabular-nums text-muted-foreground">{r.n_open.toLocaleString("vi-VN")} tin</span>
          </div>
          <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
            <span className="block h-full min-w-1 rounded-full bg-primary" style={{ width: `${(r.n_open / max) * 100}%` }} />
          </span>
        </div>
      </li>
    );
  };

  return (
    <div className="grid gap-2">
      <ol className="grid gap-0.5" aria-label="Tỉnh theo số tin đang mở">
        {head.map(item)}
      </ol>
      {rest.length > 0 && (
        <details className="group">
          <summary className="w-fit cursor-pointer rounded-md border px-2 py-1 text-xs hover:bg-muted">
            {rest.length} tỉnh khác · {restTotal.toLocaleString("vi-VN")} tin
          </summary>
          <ol start={TOP_PROVINCES + 1} className="mt-1 grid gap-0.5">
            {rest.map((r, i) => item(r, TOP_PROVINCES + i))}
          </ol>
        </details>
      )}
      {emptyCount > 0 && (
        <p className="text-xs text-muted-foreground">{emptyCount} tỉnh chưa có tin {familyName ?? "IT"} đang mở nên không hiện.</p>
      )}
    </div>
  );
}
