import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { AuthCard } from "@/components/auth/auth-card";
import { HrRequestForm, HrSignUpForm, RefreshSessionButton } from "@/components/hr/hr-forms";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { getSession } from "@/lib/auth";

export const metadata: Metadata = { title: "Đăng ký nhà tuyển dụng" };

const LINK_CLASS = "underline underline-offset-4";

export default async function HrSignUpPage() {
  const session = await getSession();

  // Khách: tạo tài khoản mới kèm thông tin công ty.
  if (!session) {
    return (
      <AuthCard
        title="Đăng ký tài khoản nhà tuyển dụng"
        description="Sau khi đăng ký, quản trị viên sẽ duyệt thông tin công ty trước khi mở chức năng đăng JD."
        footer={
          <>
            Đã có tài khoản?{" "}
            <Link href="/dang-nhap?next=/dang-ky-nha-tuyen-dung" className={LINK_CLASS}>
              Đăng nhập để gửi yêu cầu
            </Link>
            <br />
            Bạn tìm việc?{" "}
            <Link href="/dang-ky" className={LINK_CLASS}>
              Đăng ký người tìm việc
            </Link>
          </>
        }
      >
        <HrSignUpForm />
      </AuthCard>
    );
  }

  if (session.status === "locked") redirect("/dang-nhap?loi=locked");

  if (session.status === "pending_hr") {
    return (
      <AuthCard title="Yêu cầu đang chờ duyệt" description="Bạn sẽ nhận email khi quản trị viên xử lý yêu cầu.">
        <Alert>
          <AlertTitle>Đang chờ quản trị viên duyệt</AlertTitle>
          <AlertDescription>
            Khi được duyệt, bấm “Kiểm tra lại” để mở khu vực nhà tuyển dụng.
          </AlertDescription>
        </Alert>
        <RefreshSessionButton />
      </AuthCard>
    );
  }

  if (session.role === "hr") {
    return (
      <AuthCard title="Bạn đã là nhà tuyển dụng" description="Tài khoản của bạn đã được duyệt.">
        <Link href="/hr" className={buttonVariants()}>
          Vào khu vực nhà tuyển dụng
        </Link>
      </AuthCard>
    );
  }

  if (session.role === "admin") {
    return (
      <AuthCard title="Tài khoản quản trị" description="Quản trị viên không cần gửi yêu cầu nhà tuyển dụng.">
        <Link href="/admin/yeu-cau-hr" className={buttonVariants({ variant: "outline" })}>
          Xem yêu cầu HR đang chờ
        </Link>
      </AuthCard>
    );
  }

  // Seeker đang hoạt động: gửi yêu cầu nâng cấp.
  return (
    <AuthCard
      title="Chuyển sang tài khoản nhà tuyển dụng"
      description="Nhập thông tin công ty. Quản trị viên sẽ duyệt và báo kết quả qua email."
    >
      <HrRequestForm />
    </AuthCard>
  );
}
