import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { HomeMatchState } from "@/lib/home-match";
import { cn } from "@/lib/utils";

/** Thẻ số liệu trên trang chủ. `soon` = chức năng sprint sau: viền đứt, chữ mờ. */
export function StatCard({
  label,
  value,
  hint,
  soon,
}: {
  label: string;
  value?: string;
  hint?: string;
  soon?: boolean;
}) {
  return (
    <Card className={cn(soon && "border-dashed text-muted-foreground shadow-none")}>
      <CardHeader>
        <CardDescription>{label}</CardDescription>
        <CardTitle className="text-2xl">{value ?? "—"}</CardTitle>
      </CardHeader>
      {hint && <CardContent className="text-xs text-muted-foreground">{hint}</CardContent>}
    </Card>
  );
}

export function PageShell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mx-auto grid w-full max-w-6xl gap-5 px-4 py-8">
      <h1 className="text-2xl font-semibold">{title}</h1>
      {children}
    </div>
  );
}

/**
 * Thẻ Việc phù hợp trên trang chủ người tìm việc (thay thẻ giữ chỗ "Sprint 3–4"):
 * theo trạng thái CV mời tải CV, chờ đọc CV, đọc lại CV lỗi, hoặc mở Top N / Chấm độ khớp.
 */
export function MatchHomeCard({ state }: { state: HomeMatchState }) {
  const content = {
    none: {
      label: "Việc phù hợp với bạn",
      title: "Chưa có CV",
      hint: "Tải CV để nhận Top N việc phù hợp kèm điểm và lý do.",
      actions: [{ href: "/ho-so/tai-cv", text: "Tải CV", primary: true }],
    },
    reading: {
      label: "Việc phù hợp với bạn",
      title: "CV đang được đọc",
      hint: "Đọc xong là có Top N việc phù hợp. Thường mất dưới 15 giây.",
      actions: [{ href: "/ho-so", text: "Xem Hồ sơ CV", primary: false }],
    },
    failed: {
      label: "Việc phù hợp với bạn",
      title: "Chưa đọc được CV",
      hint: "Hãy phân tích lại hoặc tải bản PDF xuất từ Word.",
      actions: [{ href: "/ho-so", text: "Về Hồ sơ CV", primary: true }],
    },
  } as const;

  if (state.kind !== "ready") {
    const c = content[state.kind];
    return (
      <Card>
        <CardHeader>
          <CardDescription>{c.label}</CardDescription>
          <CardTitle className="text-2xl">{c.title}</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 text-xs text-muted-foreground">
          <p>{c.hint}</p>
          <div className="flex flex-wrap gap-2">
            {c.actions.map((a) => (
              <Link key={a.href} href={a.href} className={buttonVariants({ size: "sm", variant: a.primary ? "default" : "outline" })}>
                {a.text}
              </Link>
            ))}
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardDescription>Việc phù hợp với bạn</CardDescription>
        <CardTitle className="truncate text-base" title={state.cvLabel}>
          {state.isPrimary ? "★ " : ""}
          {state.cvLabel}
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3 text-xs text-muted-foreground">
        <p>
          Chấm theo {state.isPrimary ? "CV chính" : "CV mới nhất"}
          {state.readyCount > 1 ? ` · ${state.readyCount} CV sẵn sàng, đổi được ở trang Việc phù hợp` : ""}.
        </p>
        <div className="flex flex-wrap gap-2">
          <Link href="/viec-phu-hop" className={buttonVariants({ size: "sm" })}>
            Xem Top 10 việc phù hợp
          </Link>
          <Link href="/cham-do-khop" className={buttonVariants({ size: "sm", variant: "outline" })}>
            Chấm độ khớp
          </Link>
        </div>
      </CardContent>
    </Card>
  );
}
