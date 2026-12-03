"use server";

import { revalidatePath } from "next/cache";
import {
  adminUserErrorMessage,
  isValidRole,
  validateLockReason,
} from "@/lib/admin/users";
import { getSession } from "@/lib/auth";
import type { Role } from "@/lib/auth-rules";
import { isUuid } from "@/lib/cv";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createClient } from "@/lib/supabase/server";

export type AdminUserActionResult =
  | { ok: true; message: string }
  | { ok: false; error: string };

const NOT_CONFIGURED: AdminUserActionResult = {
  ok: false,
  error: "Chưa cấu hình Supabase (thiếu NEXT_PUBLIC_SUPABASE_URL / PUBLISHABLE_KEY).",
};

async function requireActiveAdmin(): Promise<AdminUserActionResult | null> {
  if (!isSupabaseConfigured) return NOT_CONFIGURED;
  const session = await getSession();
  if (!session || session.role !== "admin" || session.status !== "active") {
    return { ok: false, error: "Chỉ quản trị viên đang hoạt động mới có quyền thực hiện thao tác này." };
  }
  return null;
}

/** Admin đổi vai trò người dùng qua api.admin_set_role (migration 0044). */
export async function adminSetUserRoleAction(input: {
  userId: string;
  role: Role;
  orgId?: string | null;
}): Promise<AdminUserActionResult> {
  const denied = await requireActiveAdmin();
  if (denied) return denied;

  if (!isUuid(input.userId)) {
    return { ok: false, error: "Mã tài khoản không hợp lệ." };
  }
  if (!isValidRole(input.role)) {
    return { ok: false, error: "Vai trò không hợp lệ." };
  }

  let orgId: string | null = null;
  if (input.role === "hr") {
    if (!input.orgId || !isUuid(input.orgId)) {
      return { ok: false, error: "Khi chuyển sang Nhà tuyển dụng (HR), bắt buộc phải chọn công ty hợp lệ." };
    }
    orgId = input.orgId;
  }

  const supabase = await createClient();
  const { error } = await supabase.schema("api").rpc("admin_set_role", {
    p_user: input.userId,
    p_role: input.role,
    p_org: orgId,
  });
  if (error) return { ok: false, error: adminUserErrorMessage(error) };

  revalidatePath("/admin/nguoi-dung");
  revalidatePath("/admin");
  return {
    ok: true,
    message: "Đã cập nhật vai trò và thu hồi các phiên đăng nhập cũ của người dùng.",
  };
}

/** Admin khóa hoặc mở khóa tài khoản qua api.admin_set_account_status (migration 0044). */
export async function adminSetAccountStatusAction(input: {
  userId: string;
  status: "active" | "locked";
  reason?: string | null;
}): Promise<AdminUserActionResult> {
  const denied = await requireActiveAdmin();
  if (denied) return denied;

  if (!isUuid(input.userId)) {
    return { ok: false, error: "Mã tài khoản không hợp lệ." };
  }
  if (input.status !== "active" && input.status !== "locked") {
    return { ok: false, error: "Trạng thái tài khoản không hợp lệ." };
  }

  let reason: string | null = null;
  if (input.status === "locked") {
    const checked = validateLockReason(input.reason);
    if (!checked.ok) return { ok: false, error: checked.error };
    reason = checked.value;
  }

  const supabase = await createClient();
  const { error } = await supabase.schema("api").rpc("admin_set_account_status", {
    p_user: input.userId,
    p_status: input.status,
    p_reason: reason,
  });
  if (error) return { ok: false, error: adminUserErrorMessage(error) };

  revalidatePath("/admin/nguoi-dung");
  revalidatePath("/admin");
  return {
    ok: true,
    message:
      input.status === "locked"
        ? "Đã khóa tài khoản và thu hồi toàn bộ phiên đăng nhập hiện tại."
        : "Đã mở khóa tài khoản. Người dùng cần đăng nhập lại để sử dụng.",
  };
}
