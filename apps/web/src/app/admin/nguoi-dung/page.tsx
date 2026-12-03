import type { Metadata } from "next";
import Link from "next/link";
import { AdminUsersClient } from "@/components/admin/admin-users-client";
import { PageShell } from "@/components/home-cards";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import {
  ADMIN_ORG_COLUMNS,
  ADMIN_USER_COLUMNS,
  escapeIlikePattern,
  paginationRange,
  parseAdminUsersParams,
  type AdminOrgOption,
  type AdminUserRow,
} from "@/lib/admin/users";
import { requireAccess } from "@/lib/auth";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Quản lý người dùng" };

const MISSING_CODES = new Set(["42703", "PGRST204", "PGRST205"]);

export default async function AdminUsersPage({
  searchParams,
}: PageProps<"/admin/nguoi-dung">) {
  const session = await requireAccess("/admin/nguoi-dung");
  const params = await searchParams;
  const query = parseAdminUsersParams(params);
  const { from, to } = paginationRange(query.page, query.pageSize);

  const api = (await createClient()).schema("api");
  let userQuery = api
    .from("v_admin_users")
    .select(ADMIN_USER_COLUMNS, { count: "exact" });

  if (query.q) {
    userQuery = userQuery.ilike("email", `%${escapeIlikePattern(query.q)}%`);
  }
  if (query.role !== "all") {
    userQuery = userQuery.eq("role", query.role);
  }
  if (query.status !== "all") {
    userQuery = userQuery.eq("status", query.status);
  }

  const [usersRes, orgsRes] = await Promise.all([
    userQuery
      .order("created_at", { ascending: false })
      .range(from, to)
      .returns<AdminUserRow[]>(),
    api
      .from("v_admin_organizations")
      .select(ADMIN_ORG_COLUMNS)
      .order("name", { ascending: true })
      .limit(200)
      .returns<AdminOrgOption[]>(),
  ]);

  const error = usersRes.error ?? orgsRes.error;
  const missing = error ? MISSING_CODES.has(error.code) : false;

  return (
    <PageShell title="Quản lý người dùng">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          Tìm tài khoản theo email, đổi vai trò hoặc khóa/mở tài khoản. Mọi thao tác đều thu hồi phiên
          khi cần và ghi nhật ký kiểm toán.
        </p>
        <div className="flex flex-wrap gap-2">
          <Link href="/admin/yeu-cau-hr" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Yêu cầu HR
          </Link>
          <Link href="/admin" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Về tổng quan
          </Link>
        </div>
      </div>

      {error ? (
        <Alert variant="destructive" className="max-w-3xl">
          <AlertTitle>Không tải được danh sách người dùng</AlertTitle>
          <AlertDescription>
            {missing
              ? "Database chưa có migration 0044 (api.v_admin_users, api.v_admin_organizations). Báo nhóm chạy migration rồi tải lại trang."
              : "Hãy tải lại trang sau ít phút."}
          </AlertDescription>
        </Alert>
      ) : (
        <AdminUsersClient
          users={usersRes.data ?? []}
          orgs={orgsRes.data ?? []}
          totalCount={usersRes.count ?? 0}
          query={query}
          currentAdminId={session.userId}
        />
      )}
    </PageShell>
  );
}
