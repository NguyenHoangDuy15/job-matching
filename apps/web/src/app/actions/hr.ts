"use server";

import { revalidatePath } from "next/cache";
import { headers } from "next/headers";
import { authErrorMessage } from "@/lib/auth-errors";
import { hrRequestErrorMessage, validateHrFields, type HrFields } from "@/lib/hr/hr-request";
import { isSupabaseConfigured } from "@/lib/supabase/env";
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
  return { message: approve ? "Đã duyệt yêu cầu." : "Đã từ chối yêu cầu." };
}
