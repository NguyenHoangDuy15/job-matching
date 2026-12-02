import type { Metadata } from "next";
import { PageShell } from "@/components/home-cards";
import { HotFilters } from "@/components/skills/hot-filters";
import { HotList } from "@/components/skills/hot-list";
import { PairsBlock } from "@/components/skills/pairs-block";
import { ScrollOnChange } from "@/components/skills/scroll-on-change";
import { TrendChart } from "@/components/skills/trend-chart";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  JOB_FAMILIES,
  parseHotParams,
  pickWeek,
  sampleSize,
  seriesOf,
  topSkills,
  weekLabel,
  weeksOf,
  type SkillWeekRow,
} from "@/lib/skill-hot";
import { topPairs, type SkillPairRow } from "@/lib/skill-pairs";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Kỹ năng hot" };

// S6-H05 · US-27. Công khai (số liệu tổng hợp, không có dữ liệu cá nhân).
// /ky-nang-hot?nhom=<0–8>&tuan=<thứ Hai>&ky-nang=<slug>&mem=1
// Dữ liệu: api.v_skill_weekly (0028 → 0031): Share = số tin yêu cầu kỹ năng / số tin mở của nhóm nghề
// trong tuần, Wilson 95%, nhãn xu hướng (0029), kỹ năng V < 10 đã ẩn.

const COLS = "week_start, job_family_id, skill_id, skill, n_open, volume, share, delta_share, ci_low, ci_high, trend_label";

async function loadRows(family: number): Promise<{ rows: SkillWeekRow[]; hasKind: boolean } | null> {
  const api = (await createClient()).schema("api");
  const q = (cols: string) =>
    api.from("v_skill_weekly").select(cols).eq("job_family_id", family).order("week_start", { ascending: false }).limit(5000);
  const full = await q(`${COLS}, kind, category`).returns<SkillWeekRow[]>();
  if (!full.error) return { rows: full.data ?? [], hasKind: true };
  // View cũ (migration 0031 chưa chạy) chưa có kind / category: vẫn hiện, chỉ không lọc kỹ năng mềm.
  const basic = await q(COLS).returns<SkillWeekRow[]>();
  return basic.error ? null : { rows: basic.data ?? [], hasKind: false };
}

/** Kỹ năng hay đi cùng (S6-H06, api.v_skill_pairs 0030): lấy dư rồi xếp lại (lift bằng nhau thì nhiều tin chung trước). */
async function loadPairs(skill: string): Promise<SkillPairRow[] | null> {
  const { data, error } = await (await createClient())
    .schema("api")
    .from("v_skill_pairs")
    .select("period_start, skill_id, skill, partner_id, partner, n_ab, n_skill, n_partner, n_total, lift, share_given_skill")
    .eq("skill_id", skill)
    .order("lift", { ascending: false })
    .order("n_ab", { ascending: false })
    .limit(30)
    .returns<SkillPairRow[]>();
  return error ? null : topPairs(data ?? []);
}

export default async function SkillHotPage({ searchParams }: PageProps<"/ky-nang-hot">) {
  const params = parseHotParams(await searchParams);
  const family = JOB_FAMILIES.find((f) => f.id === params.family) ?? JOB_FAMILIES[0];
  const data = isSupabaseConfigured ? await loadRows(params.family) : null;

  if (!data) {
    return (
      <PageShell title="Kỹ năng hot">
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Chưa tải được số liệu kỹ năng</AlertTitle>
          <AlertDescription>Hãy tải lại trang sau ít phút.</AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const weeks = weeksOf(data.rows);
  const week = pickWeek(weeks, params.week);
  const soft = data.hasKind ? params.soft : true;
  const top = week ? topSkills(data.rows, week, { soft }) : [];
  const selected = params.skill && data.rows.some((r) => r.skill_id === params.skill) ? params.skill : (top[0]?.skill_id ?? null);
  const series = selected ? seriesOf(data.rows, selected) : [];
  const selectedName = series[series.length - 1]?.skill ?? top[0]?.skill ?? "";
  const n = week ? sampleSize(data.rows, week) : null;
  const pairs = selected ? await loadPairs(selected) : [];

  return (
    <PageShell title="Kỹ năng hot">
      <p className="max-w-3xl text-sm text-muted-foreground">
        Kỹ năng được nhiều tin tuyển dụng IT đang mở yêu cầu nhất, theo tuần và nhóm nghề. Tỉ lệ = số tin yêu cầu kỹ
        năng / số tin đang mở trong tuần. Nhãn &quot;Đang tăng&quot; / &quot;Đang giảm&quot; chỉ hiện khi thay đổi vượt
        khỏi sai số thống kê.
      </p>

      {week == null ? (
        <div className="rounded-lg border-2 border-dashed p-8 text-center text-sm text-muted-foreground">
          Chưa có số liệu kỹ năng cho nhóm nghề {family.name}. Số liệu được tính mỗi ngày từ các tin đang mở.
        </div>
      ) : (
        <>
          <HotFilters params={params} week={week} weeks={weeks} canFilterSoft={data.hasKind} />

          <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
            <section aria-labelledby="hot-top" className="grid content-start gap-2">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <h2 id="hot-top" className="font-semibold">
                  Top {top.length} kỹ năng · tuần {weekLabel(week, true)}
                </h2>
                {n != null && (
                  <p className="text-xs text-muted-foreground">
                    Cỡ mẫu: {n.toLocaleString("vi-VN")} tin {family.id === 0 ? "" : `${family.name} `}đang mở · ẩn kỹ năng
                    dưới 10 tin{data.hasKind && !soft ? " · không tính kỹ năng mềm, ngoại ngữ" : ""}
                  </p>
                )}
              </div>
              {top.length ? (
                <HotList rows={top} params={params} selected={selected} />
              ) : (
                <p className="rounded-lg border-2 border-dashed p-6 text-center text-sm text-muted-foreground">
                  Tuần này chưa có kỹ năng nào đủ 10 tin trong nhóm nghề {family.name}.
                </p>
              )}
            </section>

            <section aria-label="Xu hướng kỹ năng" className="grid scroll-mt-4 content-start gap-3 rounded-lg border p-4 lg:sticky lg:top-4 lg:self-start">
              <ScrollOnChange id="ky-nang-hot" value={params.skill} />
              {selected ? (
                <>
                  <TrendChart series={series} skill={selectedName} family={family.name} />
                  <PairsBlock skill={selectedName} pairs={pairs ?? []} params={params} unavailable={pairs == null} />
                </>
              ) : (
                <p className="text-sm text-muted-foreground">Chọn một kỹ năng để xem xu hướng.</p>
              )}
              <p className="text-xs text-muted-foreground">
                Bấm tên kỹ năng bên trái để xem xu hướng. Rê chuột lên biểu đồ (hoặc dùng phím mũi tên) để xem từng tuần.
              </p>
            </section>
          </div>
        </>
      )}
    </PageShell>
  );
}
