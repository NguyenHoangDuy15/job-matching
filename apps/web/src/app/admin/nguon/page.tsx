import type { Metadata } from "next";
import Link from "next/link";
import { AdminSourcesClient } from "@/components/admin/admin-sources-client";
import { PageShell } from "@/components/home-cards";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { CRAWL_RUN_COLUMNS, type CrawlRunRow } from "@/lib/admin/crawl-runs";
import { ADMIN_SOURCE_COLUMNS, type AdminSourceRow } from "@/lib/admin/sources";
import { requireAccess } from "@/lib/auth";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Nguồn thu thập" };

const MISSING_CODES = new Set(["42703", "PGRST204", "PGRST205"]);

export default async function AdminSourcesPage() {
  await requireAccess("/admin/nguon");

  const api = (await createClient()).schema("api");
  const [sourcesRes, runsRes] = await Promise.all([
    api
      .from("v_admin_sources")
      .select(ADMIN_SOURCE_COLUMNS)
      .order("id", { ascending: true })
      .returns<AdminSourceRow[]>(),
    api
      .from("v_admin_crawl_runs")
      .select(CRAWL_RUN_COLUMNS)
      .order("started_at", { ascending: false })
      .limit(20)
      .returns<CrawlRunRow[]>(),
  ]);

  const error = sourcesRes.error ?? runsRes.error;
  const missing = error ? MISSING_CODES.has(error.code) : false;
  const dispatchConfigured = Boolean(process.env.GITHUB_DISPATCH_TOKEN?.trim());

  return (
    <PageShell title="Nguồn thu thập dữ liệu">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          Bật/tắt nguồn crawl trên <code>ops.sources</code> và kích hoạt chạy thủ công qua GitHub Actions (
          <code>crawl-daily.yml</code>).
        </p>
        <div className="flex flex-wrap gap-2">
          <Link href="/admin/crawl-runs" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Lịch sử crawl
          </Link>
          <Link href="/admin" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Về tổng quan
          </Link>
        </div>
      </div>

      {error ? (
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được danh sách nguồn crawl</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0045 (api.v_admin_sources). Báo nhóm chạy migration rồi tải lại trang."
              : "Hãy tải lại trang sau ít phút."}
          </AlertDescription>
        </Alert>
      ) : (
        <AdminSourcesClient
          sources={sourcesRes.data ?? []}
          recentRuns={runsRes.data ?? []}
          dispatchConfigured={dispatchConfigured}
        />
      )}
    </PageShell>
  );
}
