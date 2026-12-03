"use client";

import {
  CheckCircle2,
  KeyRound,
  LoaderCircle,
  Lock,
  Search,
  Unlock,
  X,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  adminSetAccountStatusAction,
  adminSetUserRoleAction,
} from "@/app/actions/admin-users";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatDateTimeVN } from "@/lib/admin/crawl-runs";
import {
  ACCOUNT_STATUS_CLASS,
  ACCOUNT_STATUS_LABEL,
  MAX_LOCK_REASON,
  ROLE_BADGE_CLASS,
  ROLE_FILTERS,
  STATUS_FILTERS,
  buildAdminUsersHref,
  totalPages,
  type AdminOrgOption,
  type AdminUserRow,
  type AdminUsersQuery,
} from "@/lib/admin/users";
import { ROLE_LABEL, type Role } from "@/lib/auth-rules";
import { cn } from "@/lib/utils";

// S7-T01 · US-31: Bảng quản trị người dùng với tìm email debounce, phân trang server-side,
// đổi vai trò (kèm chọn công ty cho HR) và khóa/mở tài khoản có hộp xác nhận.

type ModalState =
  | { kind: "none" }
  | { kind: "role"; user: AdminUserRow; role: Role; orgId: string }
  | { kind: "status"; user: AdminUserRow; nextStatus: "active" | "locked"; reason: string };

export function AdminUsersClient({
  users,
  orgs,
  totalCount,
  query,
  currentAdminId,
}: {
  users: AdminUserRow[];
  orgs: AdminOrgOption[];
  totalCount: number;
  query: AdminUsersQuery;
  currentAdminId: string;
}) {
  const router = useRouter();
  const [searchText, setSearchText] = useState(query.q);
  const [modal, setModal] = useState<ModalState>({ kind: "none" });
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  function navigate(next: Partial<AdminUsersQuery>) {
    const href = buildAdminUsersHref({
      q: next.q !== undefined ? next.q : searchText,
      role: next.role ?? query.role,
      status: next.status ?? query.status,
      page: next.page ?? 1,
      pageSize: query.pageSize,
    });
    router.replace(href);
  }

  function handleSearchChange(value: string) {
    setSearchText(value);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      navigate({ q: value, page: 1 });
    }, 350);
  }

  function openRoleModal(user: AdminUserRow) {
    setModalError(null);
    setModal({
      kind: "role",
      user,
      role: user.role,
      orgId: user.org_id ?? orgs[0]?.id ?? "",
    });
  }

  function openStatusModal(user: AdminUserRow, nextStatus: "active" | "locked") {
    setModalError(null);
    setModal({
      kind: "status",
      user,
      nextStatus,
      reason: "",
    });
  }

  async function submitRoleChange(e: React.FormEvent) {
    e.preventDefault();
    if (modal.kind !== "role" || submitting) return;
    if (modal.role === "hr" && !modal.orgId) {
      setModalError("Vui lòng chọn công ty hợp lệ khi chuyển sang vai trò Nhà tuyển dụng (HR).");
      return;
    }
    setSubmitting(true);
    setModalError(null);
    try {
      const res = await adminSetUserRoleAction({
        userId: modal.user.user_id,
        role: modal.role,
        orgId: modal.role === "hr" ? modal.orgId : null,
      });
      if (!res.ok) {
        setModalError(res.error);
        return;
      }
      setModal({ kind: "none" });
      setNotice(res.message);
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  async function submitStatusChange(e: React.FormEvent) {
    e.preventDefault();
    if (modal.kind !== "status" || submitting) return;
    if (modal.nextStatus === "locked" && !modal.reason.trim()) {
      setModalError("Vui lòng nhập lý do khóa tài khoản.");
      return;
    }
    setSubmitting(true);
    setModalError(null);
    try {
      const res = await adminSetAccountStatusAction({
        userId: modal.user.user_id,
        status: modal.nextStatus,
        reason: modal.nextStatus === "locked" ? modal.reason : null,
      });
      if (!res.ok) {
        setModalError(res.error);
        return;
      }
      setModal({ kind: "none" });
      setNotice(res.message);
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  const pages = totalPages(totalCount, query.pageSize);
  const hasFilters = Boolean(query.q) || query.role !== "all" || query.status !== "all";

  return (
    <div className="grid gap-5">
      {notice && (
        <Alert>
          <CheckCircle2 aria-hidden />
          <AlertDescription className="flex items-center justify-between gap-2">
            <span>{notice}</span>
            <button
              type="button"
              onClick={() => setNotice(null)}
              aria-label="Đóng thông báo"
              className="text-muted-foreground hover:text-foreground"
            >
              <X className="size-4" />
            </button>
          </AlertDescription>
        </Alert>
      )}

      {/* Thanh tìm kiếm email (debounce) & bộ lọc server-side */}
      <section aria-label="Tìm kiếm và lọc người dùng" className="grid gap-3 rounded-lg border p-4">
        <div className="flex flex-wrap items-center gap-3">
          <form
            className="relative flex-1 min-w-[240px]"
            onSubmit={(e) => {
              e.preventDefault();
              if (debounceRef.current) clearTimeout(debounceRef.current);
              navigate({ q: searchText, page: 1 });
            }}
          >
            <Search
              className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <Input
              type="search"
              value={searchText}
              onChange={(e) => handleSearchChange(e.target.value)}
              placeholder="Tìm theo email (không phân biệt hoa/thường)..."
              aria-label="Tìm người dùng theo email"
              className="pl-8"
            />
          </form>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Lọc theo vai trò"
              value={query.role}
              onChange={(e) => navigate({ role: e.target.value as AdminUsersQuery["role"], page: 1 })}
              className="h-9 rounded-md border border-input bg-background px-2.5 text-sm"
            >
              {ROLE_FILTERS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <select
              aria-label="Lọc theo trạng thái"
              value={query.status}
              onChange={(e) =>
                navigate({ status: e.target.value as AdminUsersQuery["status"], page: 1 })
              }
              className="h-9 rounded-md border border-input bg-background px-2.5 text-sm"
            >
              {STATUS_FILTERS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            {hasFilters && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSearchText("");
                  if (debounceRef.current) clearTimeout(debounceRef.current);
                  router.replace("/admin/nguoi-dung");
                }}
              >
                Xóa lọc
              </Button>
            )}
          </div>
        </div>

        <p className="text-xs text-muted-foreground tabular-nums">
          Tìm thấy {totalCount.toLocaleString("vi-VN")} tài khoản · Trang {query.page} / {pages} (tối đa{" "}
          {query.pageSize} dòng/trang)
        </p>
      </section>

      {/* Bảng kết quả người dùng */}
      {users.length === 0 ? (
        <div className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
          Không tìm thấy tài khoản nào phù hợp.
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full min-w-[920px] text-sm">
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Email &amp; họ tên</th>
                <th className="px-3 py-2 font-medium">Vai trò</th>
                <th className="px-3 py-2 font-medium">Trạng thái</th>
                <th className="px-3 py-2 font-medium">Công ty</th>
                <th className="px-3 py-2 font-medium">Đăng nhập gần nhất</th>
                <th className="px-3 py-2 font-medium">Ngày tạo</th>
                <th className="px-3 py-2 text-right font-medium">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const isSelf = u.user_id === currentAdminId;
                return (
                  <tr key={u.user_id} className="border-t align-top">
                    <td className="px-3 py-2.5">
                      <div className="break-all font-medium">
                        {u.email ?? "—"}
                        {isSelf && (
                          <span className="ml-1.5 rounded bg-muted px-1.5 py-0.5 text-[11px] font-normal text-muted-foreground">
                            Bạn
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-muted-foreground">{u.full_name || "Chưa cập nhật tên"}</div>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <span
                        className={cn(
                          "inline-flex rounded-full px-2 py-0.5 text-xs font-medium",
                          ROLE_BADGE_CLASS[u.role],
                        )}
                      >
                        {ROLE_LABEL[u.role]}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={cn(
                          "inline-flex rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
                          ACCOUNT_STATUS_CLASS[u.status],
                        )}
                      >
                        {ACCOUNT_STATUS_LABEL[u.status]}
                      </span>
                      {u.status === "locked" && u.locked_reason && (
                        <p className="mt-1 max-w-xs text-xs text-muted-foreground">
                          Lý do: {u.locked_reason}
                        </p>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-xs">{u.org_name ?? "—"}</td>
                    <td className="px-3 py-2.5 text-xs whitespace-nowrap tabular-nums text-muted-foreground">
                      {u.last_sign_in_at ? formatDateTimeVN(u.last_sign_in_at) : "Chưa đăng nhập"}
                    </td>
                    <td className="px-3 py-2.5 text-xs whitespace-nowrap tabular-nums text-muted-foreground">
                      {formatDateTimeVN(u.created_at)}
                    </td>
                    <td className="px-3 py-2.5 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        <Button
                          type="button"
                          variant="outline"
                          size="xs"
                          onClick={() => openRoleModal(u)}
                        >
                          <KeyRound className="size-3" aria-hidden />
                          Đổi vai trò
                        </Button>
                        {u.status === "locked" ? (
                          <Button
                            type="button"
                            variant="outline"
                            size="xs"
                            onClick={() => openStatusModal(u, "active")}
                          >
                            <Unlock className="size-3" aria-hidden />
                            Mở khóa
                          </Button>
                        ) : (
                          <Button
                            type="button"
                            variant="destructive"
                            size="xs"
                            disabled={isSelf}
                            title={isSelf ? "Không thể tự khóa tài khoản của chính mình" : undefined}
                            onClick={() => openStatusModal(u, "locked")}
                          >
                            <Lock className="size-3" aria-hidden />
                            Khóa
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Phân trang server-side */}
      {pages > 1 && (
        <nav aria-label="Phân trang người dùng" className="flex items-center justify-between gap-3">
          <Link
            href={buildAdminUsersHref({ ...query, page: Math.max(1, query.page - 1) })}
            aria-disabled={query.page <= 1}
            className={cn(
              buttonVariants({ variant: "outline", size: "sm" }),
              query.page <= 1 && "pointer-events-none opacity-50",
            )}
          >
            ← Trang trước
          </Link>
          <span className="text-xs text-muted-foreground tabular-nums">
            Trang {query.page} / {pages}
          </span>
          <Link
            href={buildAdminUsersHref({ ...query, page: Math.min(pages, query.page + 1) })}
            aria-disabled={query.page >= pages}
            className={cn(
              buttonVariants({ variant: "outline", size: "sm" }),
              query.page >= pages && "pointer-events-none opacity-50",
            )}
          >
            Trang sau →
          </Link>
        </nav>
      )}

      {/* Hộp xác nhận Đổi vai trò */}
      {modal.kind === "role" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="dialog-role-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <form
            onSubmit={(e) => void submitRoleChange(e)}
            className="grid w-full max-w-md gap-4 rounded-lg border bg-background p-5 shadow-lg"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 id="dialog-role-title" className="font-semibold">
                  Đổi vai trò tài khoản
                </h2>
                <p className="mt-0.5 break-all text-xs text-muted-foreground">
                  {modal.user.email ?? modal.user.user_id}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModal({ kind: "none" })}
                aria-label="Đóng hộp thoại"
                className="text-muted-foreground hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>

            <label className="grid gap-1 text-xs">
              <span className="font-medium">Vai trò mới</span>
              <select
                value={modal.role}
                disabled={submitting}
                onChange={(e) => {
                  const nextRole = e.target.value as Role;
                  setModalError(null);
                  setModal({ ...modal, role: nextRole });
                }}
                className="h-9 rounded-md border border-input bg-background px-2.5 text-sm"
              >
                <option value="seeker">{ROLE_LABEL.seeker}</option>
                <option value="hr">{ROLE_LABEL.hr}</option>
                <option value="admin">{ROLE_LABEL.admin}</option>
              </select>
            </label>

            {modal.role === "hr" && (
              <label className="grid gap-1 text-xs">
                <span className="font-medium">Công ty gắn với tài khoản HR (bắt buộc)</span>
                {orgs.length === 0 ? (
                  <p className="text-destructive">
                    Chưa có công ty nào trong hệ thống. Hãy duyệt yêu cầu HR trước để tạo công ty.
                  </p>
                ) : (
                  <select
                    value={modal.orgId}
                    disabled={submitting}
                    onChange={(e) => {
                      setModalError(null);
                      setModal({ ...modal, orgId: e.target.value });
                    }}
                    className="h-9 rounded-md border border-input bg-background px-2.5 text-sm"
                  >
                    <option value="">— Chọn công ty —</option>
                    {orgs.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                        {o.email_domain ? ` (${o.email_domain})` : ""}
                      </option>
                    ))}
                  </select>
                )}
              </label>
            )}

            <p className="rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
              Thao tác này sẽ thu hồi toàn bộ phiên đăng nhập hiện có của người dùng để quyền mới có
              hiệu lực ngay và ghi 1 dòng vào nhật ký kiểm toán.
            </p>

            {modalError && (
              <Alert variant="destructive">
                <AlertDescription>{modalError}</AlertDescription>
              </Alert>
            )}

            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={submitting}
                onClick={() => setModal({ kind: "none" })}
              >
                Hủy
              </Button>
              <Button type="submit" size="sm" disabled={submitting}>
                {submitting && <LoaderCircle className="animate-spin" aria-hidden />}
                Xác nhận đổi vai trò
              </Button>
            </div>
          </form>
        </div>
      )}

      {/* Hộp xác nhận Khóa / Mở khóa */}
      {modal.kind === "status" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="dialog-status-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <form
            onSubmit={(e) => void submitStatusChange(e)}
            className="grid w-full max-w-md gap-4 rounded-lg border bg-background p-5 shadow-lg"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 id="dialog-status-title" className="font-semibold">
                  {modal.nextStatus === "locked" ? "Khóa tài khoản người dùng" : "Mở khóa tài khoản"}
                </h2>
                <p className="mt-0.5 break-all text-xs text-muted-foreground">
                  {modal.user.email ?? modal.user.user_id}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModal({ kind: "none" })}
                aria-label="Đóng hộp thoại"
                className="text-muted-foreground hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>

            {modal.nextStatus === "locked" ? (
              <>
                <label className="grid gap-1 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">Lý do khóa (bắt buộc)</span>
                    <span className="tabular-nums text-muted-foreground">
                      {modal.reason.trim().length} / {MAX_LOCK_REASON}
                    </span>
                  </div>
                  <textarea
                    rows={3}
                    maxLength={MAX_LOCK_REASON}
                    disabled={submitting}
                    value={modal.reason}
                    onChange={(e) => {
                      setModalError(null);
                      setModal({ ...modal, reason: e.target.value });
                    }}
                    placeholder="Ví dụ: Vi phạm điều khoản sử dụng / phát hiện spam..."
                    className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                  />
                </label>
                <p className="rounded-md bg-red-50 px-3 py-2 text-xs text-red-800 dark:bg-red-950 dark:text-red-200">
                  Khóa sẽ xóa toàn bộ phiên đăng nhập hiện tại và chặn truy cập dữ liệu qua RLS ngay lập tức.
                </p>
              </>
            ) : (
              <p className="rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
                Mở khóa sẽ đặt trạng thái về <strong>Hoạt động</strong> và không tự khôi phục phiên
                cũ — người dùng cần đăng nhập lại.
              </p>
            )}

            {modalError && (
              <Alert variant="destructive">
                <AlertDescription>{modalError}</AlertDescription>
              </Alert>
            )}

            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={submitting}
                onClick={() => setModal({ kind: "none" })}
              >
                Hủy
              </Button>
              <Button
                type="submit"
                size="sm"
                variant={modal.nextStatus === "locked" ? "destructive" : "default"}
                disabled={submitting}
              >
                {submitting && <LoaderCircle className="animate-spin" aria-hidden />}
                {modal.nextStatus === "locked" ? "Xác nhận khóa" : "Xác nhận mở khóa"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
