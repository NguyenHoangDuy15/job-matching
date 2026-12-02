import { ProvinceDetail } from "@/components/region/province-detail";
import { ProvinceRanks } from "@/components/region/province-ranks";
import { RegionFilters } from "@/components/region/region-filters";
import { SalaryRanges } from "@/components/region/salary-ranges";
import {
  millions,
  provinceDetail,
  provincesOf,
  regionSummary,
  TOTAL_PROVINCES,
  type RegionParams,
  type RegionRow,
} from "@/lib/region-salary";
import { JOB_FAMILIES } from "@/lib/skill-hot";

const dateText = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" });

function Stat({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="grid content-start gap-0.5 rounded-lg border p-3">
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className="text-2xl font-semibold tabular-nums">{value}</span>
      <span className="text-xs text-muted-foreground">{hint}</span>
    </div>
  );
}

/** Nội dung trang Địa phương & lương (S7-H02) từ các dòng api.v_region_salary. */
export function RegionView({ rows, params }: { rows: RegionRow[]; params: RegionParams }) {
  const family = JOB_FAMILIES.find((f) => f.id === params.family) ?? JOB_FAMILIES[0];
  const provinces = provincesOf(rows, params.family);
  const s = regionSummary(provinces);
  const salaried = provinces.filter((r) => r.p50_vnd != null);
  const lead = salaried[0];
  const detail = params.province != null ? provinceDetail(rows, params.province) : null;
  const snapshot = rows[0]?.snapshot_date;

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <p className="max-w-3xl text-sm text-muted-foreground">
          Việc IT đang mở theo tỉnh và mức lương tháng ghi trên tin tuyển dụng
          {snapshot ? `, số liệu ngày ${dateText(snapshot)}` : ""}. Bấm tên một tỉnh để xem theo nhóm nghề.
        </p>
        <RegionFilters params={params} />
      </div>

      {provinces.length === 0 ? (
        <div className="rounded-lg border-2 border-dashed p-8 text-center text-sm text-muted-foreground">
          {rows.length === 0
            ? "Chưa có số liệu theo tỉnh. Số liệu được tính mỗi ngày từ các tin đang mở."
            : `Chưa có tin ${family.name} đang mở có ghi tỉnh.`}
        </div>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat
              label={family.id === 0 ? "Tin đang mở theo tỉnh" : `Tin ${family.name} theo tỉnh`}
              value={s.total.toLocaleString("vi-VN")}
              hint="tin đăng ở nhiều tỉnh được đếm ở mỗi tỉnh"
            />
            <Stat
              label="Tỉnh có tin"
              value={`${s.provinceCount} / ${TOTAL_PROVINCES}`}
              hint={
                s.provinceCount >= 2
                  ? `${Math.round(s.top2Share * 100)}% tin ở ${s.top2Names.join(" và ")}`
                  : `toàn bộ tin ở ${s.top2Names[0]}`
              }
            />
            <Stat label="Tin có ghi lương" value={`${Math.round(s.disclosure * 100)}%`} hint="lương tháng, USD đã quy đổi ra VND" />
            <Stat
              label={lead ? `Lương giữa (P50), ${lead.province}` : "Lương giữa (P50)"}
              value={lead ? `${millions(lead.p50_vnd!)} tr` : "—"}
              hint={
                lead
                  ? salaried
                      .slice(1, 3)
                      .map((r) => `${r.province} ${millions(r.p50_vnd!)} tr`)
                      .join(" · ") || "chỉ tỉnh này đủ 20 tin có lương"
                  : "chưa tỉnh nào đủ 20 tin có lương"
              }
            />
          </div>

          {detail?.all && <ProvinceDetail all={detail.all} families={detail.families} params={params} />}
          {detail && !detail.all && (
            <p className="text-sm text-muted-foreground">Tỉnh này chưa có tin IT đang mở.</p>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            <section aria-labelledby="rank-title" className="grid content-start gap-3 rounded-lg border p-4">
              <h2 id="rank-title" className="font-semibold">
                Số tin đang mở theo tỉnh
              </h2>
              <ProvinceRanks rows={provinces} params={params} emptyCount={Math.max(0, TOTAL_PROVINCES - provinces.length)}
                familyName={family.id === 0 ? null : family.name}
              />
            </section>
            <section aria-labelledby="salary-title" className="grid content-start gap-3 rounded-lg border p-4">
              <h2 id="salary-title" className="font-semibold">
                Lương tháng theo tỉnh (triệu đồng)
              </h2>
              <SalaryRanges rows={provinces} params={params} />
            </section>
          </div>

          <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-700/60 dark:bg-amber-950/40 dark:text-amber-200">
            Lương lấy từ tin tuyển dụng có ghi lương ({Math.round(s.disclosure * 100)}% tin), mỗi tin lấy giữa khoảng (ví dụ
            &quot;15 – 25 triệu&quot; tính là 20 triệu); không phải lương thực nhận. Tỉnh ít tin thì khoảng lương rộng.
          </p>
        </>
      )}
    </>
  );
}
