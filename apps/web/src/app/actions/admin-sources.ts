"use server";

import { revalidatePath } from "next/cache";
import { adminSourceErrorMessage, parseSourceId } from "@/lib/admin/sources";
import { getSession } from "@/lib/auth";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createClient } from "@/lib/supabase/server";

export type AdminSourceActionResult =
  | { ok: true; message: string }
  | { ok: false; error: string };

/** Admin bật/tắt một nguồn crawl qua api.admin_toggle_source (migration 0045). */
export async function adminToggleSourceAction(input: {
  sourceId: number;
  isEnabled: boolean;
  hourlyEnabled?: boolean | null;
}): Promise<AdminSourceActionResult> {
  if (!isSupabaseConfigured) {
    return {
      ok: false,
      error: "Chưa cấu hình Supabase (thiếu NEXT_PUBLIC_SUPABASE_URL / PUBLISHABLE_KEY).",
    };
  }
  const session = await getSession();
  if (!session || session.role !== "admin" || session.status !== "active") {
    return { ok: false, error: "Chỉ quản trị viên đang hoạt động mới có quyền thay đổi nguồn." };
  }

  const sourceId = parseSourceId(input.sourceId);
  if (sourceId === null) {
    return { ok: false, error: "Mã nguồn không hợp lệ." };
  }

  const supabase = await createClient();
  const { error } = await supabase.schema("api").rpc("admin_toggle_source", {
    p_source_id: sourceId,
    p_is_enabled: Boolean(input.isEnabled),
    p_hourly_enabled: input.hourlyEnabled ?? null,
  });
  if (error) {
    return { ok: false, error: adminSourceErrorMessage(error).message };
  }

  revalidatePath("/admin/nguon");
  revalidatePath("/admin");
  return {
    ok: true,
    message: input.isEnabled
      ? "Đã bật nguồn thu thập. Thay đổi sẽ có hiệu lực từ lượt crawl kế tiếp."
      : "Đã tắt nguồn thu thập. Lượt đang chạy (nếu có) không bị gián đoạn; các lượt sau sẽ bỏ qua nguồn này.",
  };
}
