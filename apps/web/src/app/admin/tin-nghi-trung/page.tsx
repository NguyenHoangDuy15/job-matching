import type { Metadata } from "next";
import Link from "next/link";
import { AdminDedupClient } from "@/components/admin/admin-dedup-client";
import { PageShell } from "@/components/home-cards";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import {
  DEDUP_PAGE_SIZE,
  DEDUP_QUEUE_COLUMNS,
  parseDedupParams,
  type DedupQueueRow,
} from "@/lib/admin/dedup";
import { requireAccess } from "@/lib/auth";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Hàng đợi tin nghi trùng" };

const MISSING_CODES = new Set(["42703", "PGRST204", "PGRST205"]);

export default async function AdminDedupPage({
  searchParams,
}: PageProps<"/admin/tin-nghi-trung">) {
  await requireAccess("/admin/tin-nghi-trung");
  const params = await searchParams;
  const { status, page } = parseDedupParams(params);
  const from = (page - 1) * DEDUP_PAGE_SIZE;
  const to = from + DEDUP_PAGE_SIZE - 1;

  const api = (await createClient()).schema("api");
  let query = api
    .from("v_admin_dedup_queue")
    .select(DEDUP_QUEUE_COLUMNS, { count: "exact" })
    .eq("status", status);

  query =
    status === "pending"
      ? query.order("similarity", { ascending: false })
      : query.order("reviewed_at", { ascending: false });

  const { data, count, error } = await query
    .range(from, to)
    .returns<DedupQueueRow[]>();

  const missing = error ? MISSING_CODES.has(error.code) : false;

  return (
    <PageShell title="Hàng đợi tin nghi trùng">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          So sánh hai tin có độ tương đồng 0,70–0,85, chọn <strong>Gộp</strong> (qua{" "}
          <code>core.merge_jobs</code>) hoặc <strong>Không gộp</strong>. Quyết định được lưu bền và
          idempotent.
        </p>
        <div className="flex flex-wrap gap-2">
          <Link href="/admin/nguon" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Nguồn thu thập
          </Link>
          <Link href="/admin" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Về tổng quan
          </Link>
        </div>
      </div>

      {error ? (
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được hàng đợi tin nghi trùng</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0046 (api.v_admin_dedup_queue). Báo nhóm chạy migration rồi tải lại trang."
              : "Hãy tải lại trang sau ít phút."}
          </AlertDescription>
        </Alert>
      ) : (
        <AdminDedupClient
          rows={data ?? []}
          status={status}
          page={page}
          totalCount={count ?? 0}
          pageSize={DEDUP_PAGE_SIZE}
        />
      )}
    </PageShell>
  );
}
