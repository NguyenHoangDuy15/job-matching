"use server";

import { revalidatePath } from "next/cache";
import {
  adminDedupErrorMessage,
  sanitizeDedupNote,
  type DedupDecision,
} from "@/lib/admin/dedup";
import { getSession } from "@/lib/auth";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createClient } from "@/lib/supabase/server";

export type ResolveDedupActionResult =
  | {
      ok: true;
      jobA: number;
      jobB: number;
      decision: DedupDecision;
      alreadyResolved: boolean;
      keptJobId: number | null;
      message: string;
    }
  | { ok: false; error: string };

/** Admin duyệt cặp tin nghi trùng (Gộp / Không gộp) qua api.admin_resolve_dedup (migration 0046). */
export async function adminResolveDedupAction(input: {
  jobA: number;
  jobB: number;
  decision: DedupDecision;
  note?: string | null;
}): Promise<ResolveDedupActionResult> {
  if (!isSupabaseConfigured) {
    return {
      ok: false,
      error: "Chưa cấu hình Supabase (thiếu NEXT_PUBLIC_SUPABASE_URL / PUBLISHABLE_KEY).",
    };
  }
  const session = await getSession();
  if (!session || session.role !== "admin" || session.status !== "active") {
    return { ok: false, error: "Chỉ quản trị viên đang hoạt động mới có quyền duyệt tin nghi trùng." };
  }

  if (
    !Number.isSafeInteger(input.jobA) ||
    input.jobA <= 0 ||
    !Number.isSafeInteger(input.jobB) ||
    input.jobB <= 0 ||
    input.jobA === input.jobB
  ) {
    return { ok: false, error: "Cặp tin tuyển dụng không hợp lệ." };
  }
  if (input.decision !== "merged" && input.decision !== "distinct") {
    return { ok: false, error: "Quyết định chỉ có thể là Gộp hoặc Không gộp." };
  }

  const checkedNote = sanitizeDedupNote(input.note);
  if (!checkedNote.ok) return { ok: false, error: checkedNote.error };

  const supabase = await createClient();
  const { data, error } = await supabase.schema("api").rpc("admin_resolve_dedup", {
    p_job_a: input.jobA,
    p_job_b: input.jobB,
    p_decision: input.decision,
    p_note: checkedNote.value,
  });
  if (error) {
    return { ok: false, error: adminDedupErrorMessage(error) };
  }

  const out = data as {
    job_a?: number | string;
    job_b?: number | string;
    decision?: DedupDecision;
    kept_job_id?: number | string | null;
    already_resolved?: boolean;
  } | null;

  const jobA = Number(out?.job_a ?? Math.min(input.jobA, input.jobB));
  const jobB = Number(out?.job_b ?? Math.max(input.jobA, input.jobB));
  const alreadyResolved = Boolean(out?.already_resolved);
  const keptJobId = out?.kept_job_id != null ? Number(out.kept_job_id) : null;
  const decision = out?.decision ?? input.decision;

  revalidatePath("/admin/tin-nghi-trung");
  revalidatePath("/admin");

  const label = decision === "merged" ? `Đã gộp tin #${jobB} vào tin #${jobA}` : `Đã đánh dấu cặp #${jobA} / #${jobB} là Không gộp`;
  return {
    ok: true,
    jobA,
    jobB,
    decision,
    alreadyResolved,
    keptJobId,
    message: alreadyResolved ? `${label} (đã được lưu trước đó).` : `${label}.`,
  };
}
