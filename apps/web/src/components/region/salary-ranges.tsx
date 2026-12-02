import Link from "next/link";
import {
  millions,
  MIN_SALARY_N,
  regionHref,
  salaryAxis,
  type RegionParams,
  type RegionRow,
} from "@/lib/region-salary";

/**
 * Lương tháng theo tỉnh (S7-H02 · wireframe S6-H09 màn 1): thanh P25–P75 + vạch P50 trên trục chung.
 * Số in sẵn dưới tên tỉnh (không cần rê chuột, đọc được trên điện thoại); rê chuột: số tin có lương.
 * Tỉnh dưới 20 tin có lương: chỉ ghi số tin (lương đã ẩn ở mart, web không tự tính).
 */
export function SalaryRanges({ rows, params, maxHidden = 3 }: { rows: RegionRow[]; params: RegionParams; maxHidden?: number }) {
  const shown = rows.filter((r) => r.p25_vnd != null && r.p50_vnd != null && r.p75_vnd != null);
  const hidden = rows.filter((r) => r.p50_vnd == null).slice(0, maxHidden);
  const axis = salaryAxis(shown);
  const pct = (v: number) => `${(Math.min(v, axis.max) / axis.max) * 100}%`;

  return (
    <div className="grid gap-3">
      {shown.length > 0 && (
        <>
          <div className="relative ml-0 h-4 text-[11px] tabular-nums text-muted-foreground" aria-hidden>
            {axis.ticks.map((t) => (
              <span key={t} className="absolute -translate-x-1/2 first:translate-x-0 last:-translate-x-full" style={{ left: pct(t) }}>
                {millions(t)}
              </span>
            ))}
          </div>
          <ul className="grid gap-3" aria-label="Khoảng lương P25 – P75 theo tỉnh, triệu đồng một tháng">
            {shown.map((r) => (
              <li key={r.province_code} className="grid gap-1 text-sm">
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <Link
                    href={`${regionHref({ ...params, province: r.province_code })}#chi-tiet-tinh`}
                    className="font-medium hover:underline"
                  >
                    {r.province}
                  </Link>
                  <span className="tabular-nums text-muted-foreground">
                    {millions(r.p25_vnd!)} – <b className="font-semibold text-foreground">{millions(r.p50_vnd!)}</b> –{" "}
                    {millions(r.p75_vnd!)} tr · {r.n_with_salary.toLocaleString("vi-VN")} tin
                  </span>
                </div>
                <div
                  className="relative h-3"
                  title={`P25 ${millions(r.p25_vnd!)} tr · P50 ${millions(r.p50_vnd!)} tr · P75 ${millions(r.p75_vnd!)} tr · ${r.n_with_salary.toLocaleString("vi-VN")} tin có lương`}
                >
                  <span className="absolute inset-x-0 top-1/2 h-px -translate-y-1/2 bg-border" aria-hidden />
                  {axis.ticks.slice(1, -1).map((t) => (
                    <span key={t} className="absolute top-0 h-full w-px bg-border/60" style={{ left: pct(t) }} aria-hidden />
                  ))}
                  <span
                    className="absolute top-0 h-full rounded-full bg-primary/35"
                    style={{ left: pct(r.p25_vnd!), width: `calc(${pct(r.p75_vnd!)} - ${pct(r.p25_vnd!)})` }}
                    aria-hidden
                  />
                  <span
                    className="absolute -top-0.5 h-4 w-0.5 -translate-x-1/2 rounded-full bg-primary"
                    style={{ left: pct(r.p50_vnd!) }}
                    aria-hidden
                  />
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      {shown.length === 0 && (
        <p className="rounded-lg border-2 border-dashed p-4 text-center text-sm text-muted-foreground">
          Nhóm nghề này chưa có tỉnh nào đủ {MIN_SALARY_N} tin có lương để so.
        </p>
      )}
      {hidden.length > 0 && (
        <ul className="grid gap-1 text-sm">
          {hidden.map((r) => (
            <li key={r.province_code} className="flex flex-wrap items-baseline gap-x-3">
              <span>{r.province}</span>
              <span className="text-xs italic text-muted-foreground">
                chưa đủ {MIN_SALARY_N} tin có lương ({r.n_with_salary.toLocaleString("vi-VN")} tin) để tính
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-muted-foreground">
        Thanh nhạt = một nửa số tin có lương nằm trong khoảng này (P25 – P75); vạch đậm = lương giữa (P50). Tỉnh dưới{" "}
        {MIN_SALARY_N} tin có lương chỉ hiện số tin.
      </p>
    </div>
  );
}
