"use server";

import { revalidatePath } from "next/cache";
import { headers } from "next/headers";
import { authErrorMessage } from "@/lib/auth-errors";
import { isUuid } from "@/lib/cv";
import { hrKeepErrorMessage } from "@/lib/hr/candidate-detail";
import { hrRequestErrorMessage, validateHrFields, type HrFields } from "@/lib/hr/hr-request";
import {
  hrSaveJobErrorMessage,
  validateJdForm,
  type JdFormValues,
  type SaveJobAction,
} from "@/lib/hr/jd-parse";
import {
  hrReviewErrorMessage,
  isReviewStatus,
  sanitizeReviewNote,
} from "@/lib/hr/shortlist-export";
import type { ReviewStatus } from "@/lib/hr/hr-rank";
import { sendHrReviewEmail } from "@/lib/email/hr-review";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { guardRequest } from "@/lib/security/request-guard";
import { createClient } from "@/lib/supabase/server";
import type { FormState } from "./auth";

const NOT_CONFIGURED: FormState = {
  error: "Chưa cấu hình Supabase (thiếu NEXT_PUBLIC_SUPABASE_URL / PUBLISHABLE_KEY).",
};

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

async function siteOrigin(): Promise<string> {
  const h = await headers();
  const host = h.get("x-forwarded-host") ?? h.get("host") ?? "localhost:3000";
  const proto = h.get("x-forwarded-proto") ?? (host.startsWith("localhost") ? "http" : "https");
  return `${proto}://${host}`;
}

function text(formData: FormData, key: string): string {
  const value = formData.get(key);
  return typeof value === "string" ? value.trim() : "";
}

function hrFields(formData: FormData): HrFields {
  return {
    companyName: text(formData, "company_name"),
    website: text(formData, "website"),
    workEmail: text(formData, "work_email").toLowerCase(),
    position: text(formData, "position"),
  };
}

/** Khách chưa có tài khoản: tạo tài khoản kèm metadata HR, trigger handle_new_user tạo yêu cầu chờ duyệt. */
export async function hrSignUpAction(_prev: FormState, formData: FormData): Promise<FormState> {
  if (!isSupabaseConfigured) return NOT_CONFIGURED;

  const email = text(formData, "email").toLowerCase();
  const password = String(formData.get("password") ?? "");
  const confirm = String(formData.get("confirm") ?? "");
  const fullName = text(formData, "full_name");
  const fields = hrFields(formData);

  if (!EMAIL_RE.test(email)) return { error: "Email không hợp lệ." };
  if (password.length < 8) return { error: "Mật khẩu cần ít nhất 8 ký tự." };
  if (password !== confirm) return { error: "Hai lần nhập mật khẩu không khớp." };
  if (!fullName) return { error: "Vui lòng nhập họ tên." };
  if (fullName.length > 120) return { error: "Họ tên quá dài (tối đa 120 ký tự)." };
  const invalid = validateHrFields(fields);
  if (invalid) return { error: invalid };
  if (formData.get("agree") !== "on") return { error: "Bạn cần đồng ý Điều khoản để đăng ký." };

  const supabase = await createClient();
  const guard = await guardRequest({
    bucket: "hr_signup",
    supabase,
    turnstileAction: "hr_signup",
    formData,
  });
  if (!guard.ok) return { error: guard.error };

  const { data, error } = await supabase.auth.signUp({
    email,
    password,
    options: {
      emailRedirectTo: `${await siteOrigin()}/auth/callback?next=/hr`,
      data: {
        requested_role: "hr",
        full_name: fullName,
        company_name: fields.companyName,
        website: fields.website || null,
        work_email: fields.workEmail,
        position: fields.position || null,
      },
    },
  });

  if (error) {
    const taken = error.code === "user_already_exists" || error.code === "email_exists";
    return { error: authErrorMessage(error), emailTaken: taken };
  }
  if (data.user && data.user.identities?.length === 0) {
    return { error: "Email này đã được đăng ký.", emailTaken: true };
  }
  if (data.session) {
    revalidatePath("/", "layout");
    return { message: "Đã tạo tài khoản. Yêu cầu nhà tuyển dụng của bạn đang chờ quản trị viên duyệt." };
  }
  return {
    message: `Đã gửi email xác nhận tới ${email}. Sau khi xác nhận, yêu cầu nhà tuyển dụng sẽ chờ quản trị viên duyệt.`,
  };
}

/** Người đã đăng nhập (seeker): gửi yêu cầu nâng lên nhà tuyển dụng qua RPC. */
export async function requestHrAction(_prev: FormState, formData: FormData): Promise<FormState> {
  if (!isSupabaseConfigured) return NOT_CONFIGURED;

  const fields = hrFields(formData);
  const invalid = validateHrFields(fields);
  if (invalid) return { error: invalid };

  const supabase = await createClient();
  const { error } = await supabase.schema("api").rpc("request_hr_account", {
    p_company_name: fields.companyName,
    p_website: fields.website || null,
    p_work_email: fields.workEmail,
    p_position: fields.position || null,
  });
  if (error) return { error: hrRequestErrorMessage(error) };

  // JWT cũ vẫn mang account_status=active; làm mới để nhận pending_hr.
  await supabase.auth.refreshSession();
  revalidatePath("/dang-ky-nha-tuyen-dung");
  revalidatePath("/hr");
  return { message: "Đã gửi yêu cầu. Quản trị viên sẽ xem xét và báo kết quả cho bạn." };
}

/** Admin duyệt hoặc từ chối một yêu cầu HR. */
export async function reviewHrRequestAction(_prev: FormState, formData: FormData): Promise<FormState> {
  if (!isSupabaseConfigured) return NOT_CONFIGURED;

  const requestId = Number(formData.get("request_id"));
  if (!Number.isInteger(requestId) || requestId <= 0) return { error: "Không tìm thấy yêu cầu." };
  const approve = formData.get("approve") === "true";
  const note = text(formData, "note");
  if (note.length > 1000) return { error: "Ghi chú quá dài (tối đa 1000 ký tự)." };

  const supabase = await createClient();
  const { error } = await supabase.schema("api").rpc("admin_review_hr_request", {
    p_request_id: requestId,
    p_approve: approve,
    p_note: note || null,
  });
  if (error) return { error: hrRequestErrorMessage(error) };

  revalidatePath("/admin/yeu-cau-hr");
  const done = approve ? "Đã duyệt yêu cầu." : "Đã từ chối yêu cầu.";

  // Gửi email kết quả. Lỗi gửi mail không rollback việc duyệt: chỉ log và báo admin.
  const { data: row } = await supabase
    .schema("api")
    .from("v_admin_hr_requests")
    .select("id, email, full_name, company_name, work_email, note")
    .eq("id", requestId)
    .maybeSingle<{
      id: number;
      email: string | null;
      full_name: string | null;
      company_name: string;
      work_email: string | null;
      note: string | null;
    }>();
  const to = row?.work_email ?? row?.email;
  if (!row || !to) {
    console.error(`[hr-review] Không tìm thấy email người nhận cho yêu cầu ${requestId}.`);
    return { message: `${done} Không gửi được email (không tìm thấy địa chỉ người nhận).` };
  }

  const sent = await sendHrReviewEmail(to, {
    approve,
    companyName: row.company_name,
    fullName: row.full_name,
    note: row.note ?? note,
    siteUrl: await siteOrigin(),
  });
  if (!sent.ok) {
    console.error(`[hr-review] Gửi email yêu cầu ${requestId} thất bại: ${sent.error}`);
    return {
      message: sent.skipped
        ? `${done} Chưa cấu hình Resend nên không gửi email.`
        : `${done} Gửi email thất bại, hãy báo kết quả cho người dùng theo cách khác.`,
    };
  }
  return { message: `${done} Đã gửi email tới ${to}.` };
}

export type SaveHrJobResult =
  | { ok: true; id: number; publicId: string; skillsCount: number; action: SaveJobAction }
  | { ok: false; error: string; field?: "title" | "years_exp_min" };

/** HR tạo mới hoặc cập nhật JD kèm danh sách kỹ năng bắt buộc / ưu tiên qua api.hr_save_job (0032). */
export async function saveHrJobAction(input: {
  jobId: number | null;
  action: SaveJobAction;
  values: JdFormValues;
}): Promise<SaveHrJobResult> {
  if (!isSupabaseConfigured) {
    return { ok: false, error: NOT_CONFIGURED.error! };
  }

  const checked = validateJdForm(input.values, input.action, input.jobId);
  if (!checked.ok) return checked;

  const supabase = await createClient();
  const { data, error } = await supabase.schema("api").rpc("hr_save_job", checked.args);
  if (error) return { ok: false, error: hrSaveJobErrorMessage(error) };

  const out = data as { id?: number | string; public_id?: string; skills?: number } | null;
  const savedId = Number(out?.id);
  if (!Number.isSafeInteger(savedId) || savedId <= 0) {
    return { ok: false, error: "Chưa nhận được mã JD sau khi lưu. Hãy tải lại danh sách để kiểm tra." };
  }

  revalidatePath("/hr");
  revalidatePath("/hr/tin-tuyen-dung");
  revalidatePath(`/hr/tin-tuyen-dung/${savedId}`);
  return {
    ok: true,
    id: savedId,
    publicId: typeof out?.public_id === "string" ? out.public_id : "",
    skillsCount: typeof out?.skills === "number" ? out.skills : checked.args.p_skills.length,
    action: input.action,
  };
}

export type ReviewHrCandidateResult =
  | { ok: true; status: ReviewStatus; note: string | null; updatedAt: string | null }
  | { ok: false; error: string };

/** HR cập nhật trạng thái Mới/Shortlist/Loại và ghi chú cho đúng cặp (job_id, cv_id) (S6-T06). */
export async function reviewHrCandidateAction(input: {
  jobId: number;
  cvId: string;
  status: ReviewStatus;
  note?: string | null;
}): Promise<ReviewHrCandidateResult> {
  if (!isSupabaseConfigured) {
    return { ok: false, error: NOT_CONFIGURED.error! };
  }
  if (!Number.isSafeInteger(input.jobId) || input.jobId <= 0 || !isUuid(input.cvId)) {
    return { ok: false, error: "Không tìm thấy ứng viên thuộc tin tuyển dụng này." };
  }
  if (!isReviewStatus(input.status)) {
    return { ok: false, error: "Trạng thái đánh giá không hợp lệ." };
  }
  const checkedNote = sanitizeReviewNote(input.note);
  if (!checkedNote.ok) return { ok: false, error: checkedNote.error };

  const supabase = await createClient();
  const { data, error } = await supabase.schema("api").rpc("hr_review_candidate", {
    p_job_id: input.jobId,
    p_cv_id: input.cvId,
    p_status: input.status,
    p_note: checkedNote.value,
  });
  if (error) return { ok: false, error: hrReviewErrorMessage(error) };

  const out = data as { status?: string; note?: string | null; updated_at?: string | null } | null;
  revalidatePath(`/hr/tin-tuyen-dung/${input.jobId}/ung-vien`);
  revalidatePath(`/hr/tin-tuyen-dung/${input.jobId}/ung-vien/${input.cvId}`);
  return {
    ok: true,
    status: isReviewStatus(out?.status) ? out.status : input.status,
    note: typeof out?.note === "string" ? out.note : null,
    updatedAt: typeof out?.updated_at === "string" ? out.updated_at : null,
  };
}

export type SetHrCvKeepResult =
  | { ok: true; keep: boolean; deleteAfter: string | null }
  | { ok: false; error: string };

/** HR bật/tắt giữ lại CV (keep = true không bị xóa tự động sau 30 ngày) qua api.hr_set_cv_keep (S6-T08). */
export async function setHrCvKeepAction(input: {
  jobId: number;
  cvId: string;
  keep: boolean;
}): Promise<SetHrCvKeepResult> {
  if (!isSupabaseConfigured) {
    return { ok: false, error: NOT_CONFIGURED.error! };
  }
  if (!Number.isSafeInteger(input.jobId) || input.jobId <= 0 || !isUuid(input.cvId)) {
    return { ok: false, error: "Không tìm thấy CV thuộc công ty bạn." };
  }

  const supabase = await createClient();
  const { data, error } = await supabase.schema("api").rpc("hr_set_cv_keep", {
    p_cv_id: input.cvId,
    p_keep: Boolean(input.keep),
  });
  if (error) return { ok: false, error: hrKeepErrorMessage(error) };

  const out = data as { keep?: boolean; delete_after?: string | null } | null;
  revalidatePath(`/hr/tin-tuyen-dung/${input.jobId}/ung-vien/${input.cvId}`);
  revalidatePath(`/hr/tin-tuyen-dung/${input.jobId}/ung-vien`);
  return {
    ok: true,
    keep: typeof out?.keep === "boolean" ? out.keep : Boolean(input.keep),
    deleteAfter: typeof out?.delete_after === "string" ? out.delete_after : null,
  };
}
