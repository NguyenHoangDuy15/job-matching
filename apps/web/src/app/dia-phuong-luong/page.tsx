import type { Metadata } from "next";
import { PageShell } from "@/components/home-cards";
import { RegionView } from "@/components/region/region-view";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { parseRegionParams, type RegionRow } from "@/lib/region-salary";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Địa phương & lương" };

// S7-H02 · US-28. Công khai như Kỹ năng hot (số liệu tổng hợp). /dia-phuong-luong?nhom=<0–8>&tinh=<mã tỉnh>
// Dữ liệu: api.v_region_salary (0036): ngày mới nhất, tỉnh × nhóm nghề (0 = mọi nhóm); P25–P75 đã ẩn (null)
// khi dưới 20 tin có lương. Không vẽ bản đồ: tin dồn ở 2 tỉnh, 1/3 số tỉnh trống (wireframe S6-H09 mục 5).

const COLS =
  "snapshot_date, province_code, province, region, job_family_id, job_family, n_open, n_with_salary, disclosure_rate_pct, p25_vnd, p50_vnd, p75_vnd";

async function loadRows(): Promise<RegionRow[] | null> {
  const { data, error } = await (await createClient())
    .schema("api")
    .from("v_region_salary")
    .select(COLS)
    .limit(1000)
    .returns<RegionRow[]>();
  return error ? null : (data ?? []);
}

export default async function RegionSalaryPage({ searchParams }: PageProps<"/dia-phuong-luong">) {
  const params = parseRegionParams(await searchParams);
  const rows = isSupabaseConfigured ? await loadRows() : null;

  if (!rows) {
    return (
      <PageShell title="Địa phương & lương">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Chưa tải được số liệu theo tỉnh</AlertTitle>
          <AlertDescription>Hãy tải lại trang sau ít phút.</AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  return (
    <PageShell title="Địa phương & lương">
      <RegionView rows={rows} params={params} />
    </PageShell>
  );
}
