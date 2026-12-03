"use client";

import { useRouter } from "next/navigation";
import { useActionState, useState, useTransition } from "react";
import type { FormState } from "@/app/actions/auth";
import { hrSignUpAction, requestHrAction, reviewHrRequestAction } from "@/app/actions/hr";
import { Field, FormMessages } from "@/components/auth/auth-forms";
import { TurnstileWidget } from "@/components/security/turnstile-widget";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { createClient } from "@/lib/supabase/client";

const initial: FormState = {};

const TEXTAREA_CLASS =
  "w-full min-w-0 rounded-lg border border-input bg-transparent px-2.5 py-1 text-base md:text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30";

/** Các trường thông tin công ty dùng chung cho đăng ký mới và nâng cấp tài khoản. */
function CompanyFields() {
  return (
    <>
      <Field id="company_name" label="Tên công ty" autoComplete="organization" maxLength={200} required />
      <Field id="website" label="Website công ty (không bắt buộc)" type="url" placeholder="https://" />
      <Field id="work_email" label="Email công việc" type="email" autoComplete="email" required />
      <Field id="position" label="Chức vụ (không bắt buộc)" autoComplete="organization-title" maxLength={100} />
    </>
  );
}

export function HrSignUpForm() {
  const [state, action, pending] = useActionState(hrSignUpAction, initial);
  return (
    <form action={action} className="grid gap-3">
      <Field id="full_name" label="Họ tên" autoComplete="name" maxLength={120} required />
      <Field id="email" label="Email đăng nhập" type="email" autoComplete="email" required />
      <Field
        id="password"
        label="Mật khẩu (ít nhất 8 ký tự)"
        type="password"
        autoComplete="new-password"
        minLength={8}
        required
      />
      <Field id="confirm" label="Nhập lại mật khẩu" type="password" autoComplete="new-password" required />
      <CompanyFields />
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" name="agree" className="mt-0.5" required />
        <span>Tôi đồng ý Điều khoản sử dụng và Chính sách quyền riêng tư</span>
      </label>
      <TurnstileWidget action="hr_signup" resetSignal={state} />
      <Button type="submit" disabled={pending}>
        {pending ? "Đang gửi đăng ký…" : "Đăng ký nhà tuyển dụng"}
      </Button>
      <FormMessages state={state} />
    </form>
  );
}

export function HrRequestForm() {
  const [state, action, pending] = useActionState(requestHrAction, initial);
  return (
    <form action={action} className="grid gap-3">
      <CompanyFields />
      <Button type="submit" disabled={pending}>
        {pending ? "Đang gửi…" : "Gửi yêu cầu"}
      </Button>
      <FormMessages state={state} />
    </form>
  );
}

export function HrReviewForm({ requestId }: { requestId: number }) {
  const [state, action, pending] = useActionState(reviewHrRequestAction, initial);
  const noteId = `note-${requestId}`;
  return (
    <form action={action} className="grid gap-2">
      <input type="hidden" name="request_id" value={requestId} />
      <div className="grid gap-1">
        <Label htmlFor={noteId} className="text-xs">
          Ghi chú (gửi kèm email kết quả)
        </Label>
        <textarea id={noteId} name="note" rows={2} maxLength={1000} className={TEXTAREA_CLASS} />
      </div>
      <div className="flex gap-2">
        <Button type="submit" name="approve" value="true" size="sm" disabled={pending}>
          Duyệt
        </Button>
        <Button type="submit" name="approve" value="false" size="sm" variant="outline" disabled={pending}>
          Từ chối
        </Button>
      </div>
      <FormMessages state={state} />
    </form>
  );
}

/** Làm mới JWT để nhận role/org_id mới sau khi admin duyệt, rồi tải lại dữ liệu server. */
export function RefreshSessionButton() {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [error, setError] = useState<string | null>(null);

  function refresh() {
    setError(null);
    startTransition(async () => {
      const { error: refreshError } = await createClient().auth.refreshSession();
      if (refreshError) {
        setError("Không làm mới được phiên đăng nhập. Hãy đăng xuất rồi đăng nhập lại.");
        return;
      }
      router.refresh();
    });
  }

  return (
    <div className="grid justify-items-start gap-2">
      <Button type="button" variant="outline" onClick={refresh} disabled={pending}>
        {pending ? "Đang kiểm tra…" : "Kiểm tra lại"}
      </Button>
      {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}
    </div>
  );
}
