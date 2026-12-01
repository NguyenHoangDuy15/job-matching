import Link from "next/link";
import { MatchHomeCard, PageShell, StatCard } from "@/components/home-cards";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { getSession } from "@/lib/auth";
import { homeMatchState, type HomeCvRow, type HomeMatchState } from "@/lib/home-match";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createClient } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";

/**
 * Số tin IT đang mở (view api.v_open_jobs); `lastHours` = chỉ đếm tin thấy lần đầu trong N giờ qua.
 * null khi DB chưa sẵn sàng.
 */
async function countOpenJobs(lastHours?: number): Promise<number | null> {
  if (!isSupabaseConfigured) return null;
  const supabase = await createClient();
  let query = supabase.schema("api").from("v_open_jobs").select("id", { count: "exact", head: true });
  if (lastHours) {
    const since = new Date(Date.now() - lastHours * 3_600_000);
    query = query.gte("first_seen_at", since.toISOString());
  }
  const { count, error } = await query;
  return error ? null : count;
}

/** Trạng thái CV cho thẻ Việc phù hợp (api.v_my_cvs, RLS chỉ trả CV của mình). null = không đọc được, ẩn thẻ. */
async function matchState(): Promise<HomeMatchState | null> {
  const { data, error } = await (await createClient())
    .schema("api")
    .from("v_my_cvs")
    .select("id, mime, original_name, parse_status, is_primary, created_at")
    .returns<HomeCvRow[]>();
  return error ? null : homeMatchState(data ?? []);
}

const fmt = (n: number | null) => (n === null ? undefined : n.toLocaleString("vi-VN"));

function SearchBox() {
  // Trang /viec-lam đọc ?q= để tìm kiếm.
  return (
    <form action="/viec-lam" className="flex gap-2">
      <Input
        name="q"
        aria-label="Từ khóa tìm việc"
        placeholder="Tìm việc: chức danh, kỹ năng, công ty… (gõ không dấu được)"
        className="h-10"
      />
      <button type="submit" className={cn(buttonVariants({ size: "lg" }), "h-10 px-5")}>
        Tìm
      </button>
    </form>
  );
}

export default async function HomePage() {
  const [session, openJobs] = await Promise.all([getSession(), countOpenJobs()]);
  const jobsValue = fmt(openJobs);

  if (!session) {
    return (
      <PageShell title="Việc làm IT thật, ghép với CV của bạn có giải thích">
        <p className="max-w-2xl text-muted-foreground">
          Tin tuyển dụng IT được thu thập mỗi ngày từ nhiều trang tuyển dụng lớn. Tạo tài khoản để
          tải CV và nhận gợi ý việc phù hợp kèm lý do.
        </p>
        <SearchBox />
        <div className="flex gap-2">
          <Link href="/dang-ky" className={buttonVariants()}>
            Tạo tài khoản
          </Link>
          <Link href="/viec-lam" className={buttonVariants({ variant: "outline" })}>
            Xem việc làm
          </Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <StatCard label="Việc IT đang mở" value={jobsValue} hint="Cập nhật mỗi ngày từ các trang tuyển dụng" />
        </div>
      </PageShell>
    );
  }

  const name = session.email?.split("@")[0] ?? "bạn";
  const [newJobs, match] = await Promise.all([
    countOpenJobs(24),
    session.role === "seeker" ? matchState() : Promise.resolve(null),
  ]);
  return (
    <PageShell title={`Chào ${name}`}>
      <SearchBox />
      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard label="Việc IT đang mở" value={jobsValue} hint="Từ các nguồn đang bật" />
        <StatCard label="Việc mới 24 giờ" value={fmt(newJobs)} hint="Tin thấy lần đầu trong 24 giờ qua" />
        {match && <MatchHomeCard state={match} />}
      </div>
    </PageShell>
  );
}
