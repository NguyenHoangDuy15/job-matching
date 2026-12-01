import type { Metadata } from "next";
import Link from "next/link";
import { PageShell, StatCard } from "@/components/home-cards";
import { RefreshSessionButton } from "@/components/hr/hr-forms";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { requireAccess } from "@/lib/auth";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Nhà tuyển dụng" };

export default async function HrHomePage() {
  // Proxy đã chặn; kiểm lại ở đây phòng khi matcher của proxy bị đổi.
  const session = await requireAccess("/hr");

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Tài khoản nhà tuyển dụng">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Yêu cầu tài khoản nhà tuyển dụng của bạn đang chờ quản trị viên duyệt. Khi được duyệt, các
            chức năng đăng JD và xếp hạng ứng viên sẽ mở.
          </AlertDescription>
        </Alert>
        <RefreshSessionButton />
      </PageShell>
    );
  }

  // Số JD đang tuyển thật (S5-T04). View chưa có hoặc lỗi → giữ thẻ "sắp có".
  const api = (await createClient()).schema("api");
  const { count: openCount, error: openError } = await api
    .from("v_hr_my_jobs")
    .select("id", { count: "exact", head: true })
    .eq("ui_status", "open");

  return (
    <PageShell title="Tổng quan tuyển dụng">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">Theo dõi JD và ứng viên của công ty bạn.</p>
        <div className="flex flex-wrap items-center gap-2">
          <Link href="/hr/tin-tuyen-dung" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Xem tin tuyển dụng
          </Link>
          <Link href="/hr/tin-tuyen-dung/moi" className={buttonVariants({ size: "sm" })}>
            Tạo JD mới
          </Link>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {openError ? (
          <StatCard label="JD đang tuyển" hint="Chưa tải được số liệu" soon />
        ) : (
          <StatCard label="JD đang tuyển" value={String(openCount ?? 0)} hint="Xem ở trang Tin tuyển dụng" />
        )}
        <StatCard label="CV ứng viên đã tải" hint="Tải lô CV (Sprint 6)" soon />
        <StatCard label="Shortlist" hint="Sprint 6" soon />
      </div>
      <p className="text-sm text-muted-foreground">
        Bạn chỉ thấy dữ liệu của công ty mình. HR công ty khác không xem được JD hay CV của bạn.
      </p>
    </PageShell>
  );
}
