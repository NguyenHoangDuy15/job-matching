import { X } from "lucide-react";
import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import {
  jobsInProvince,
  millions,
  MIN_SALARY_N,
  regionHref,
  salaryRangeText,
  type RegionParams,
  type RegionRow,
} from "@/lib/region-salary";
import { cn } from "@/lib/utils";

/** Bấm một tỉnh (S7-H02 · wireframe S6-H09 màn 2): bảng theo nhóm nghề + link sang Việc làm lọc theo tỉnh. */
export function ProvinceDetail({
  all,
  families,
  params,
}: {
  all: RegionRow;
  families: RegionRow[];
  params: RegionParams;
}) {
  return (
    <section id="chi-tiet-tinh" aria-labelledby="chi-tiet-tinh-title" className="grid scroll-mt-4 gap-3 rounded-lg border p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid gap-0.5">
          <h2 id="chi-tiet-tinh-title" className="text-lg font-semibold">
            {all.province}
          </h2>
          <p className="text-xs text-muted-foreground">
            {all.n_open.toLocaleString("vi-VN")} tin đang mở · {Math.round(all.disclosure_rate_pct)}% ghi lương
            {all.p50_vnd != null ? ` · lương giữa ${millions(all.p50_vnd)} tr` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link href={jobsInProvince(all.province_code)} className={cn(buttonVariants({ variant: "outline", size: "sm" }))}>
            Xem {all.n_open.toLocaleString("vi-VN")} việc ở {all.province} →
          </Link>
          <Link
            href={regionHref({ ...params, province: null })}
            scroll={false}
            className={cn(buttonVariants({ variant: "ghost", size: "icon-sm" }))}
            aria-label="Đóng chi tiết tỉnh"
          >
            <X className="size-4" aria-hidden />
          </Link>
        </div>
      </div>
      {families.length ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[28rem] text-sm">
            <thead className="border-b text-left text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="py-1.5 pr-3 font-medium">Nhóm nghề</th>
                <th scope="col" className="py-1.5 pr-3 text-right font-medium">Tin</th>
                <th scope="col" className="py-1.5 pr-3 text-right font-medium">Có lương</th>
                <th scope="col" className="py-1.5 font-medium">P25 – P50 – P75 (triệu)</th>
              </tr>
            </thead>
            <tbody>
              {families.map((r) => {
                const range = salaryRangeText(r);
                return (
                  <tr key={r.job_family_id} className="border-b last:border-0">
                    <th scope="row" className="py-1.5 pr-3 text-left font-normal">{r.job_family ?? `Nhóm ${r.job_family_id}`}</th>
                    <td className="py-1.5 pr-3 text-right tabular-nums">{r.n_open.toLocaleString("vi-VN")}</td>
                    <td className="py-1.5 pr-3 text-right tabular-nums">{r.n_with_salary.toLocaleString("vi-VN")}</td>
                    <td className="py-1.5 tabular-nums">
                      {range ?? <span className="text-xs italic text-muted-foreground">chưa đủ {MIN_SALARY_N} tin có lương</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Các tin ở tỉnh này chưa được xếp nhóm nghề.</p>
      )}
    </section>
  );
}
