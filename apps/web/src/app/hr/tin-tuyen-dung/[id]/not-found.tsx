import Link from "next/link";
import { PageShell } from "@/components/home-cards";
import { buttonVariants } from "@/components/ui/button";

export default function HrJobNotFound() {
  return (
    <PageShell title="Không tìm thấy JD">
      <p className="text-sm text-muted-foreground">
        Tin tuyển dụng này không tồn tại hoặc thuộc công ty khác nên bạn không có quyền xem.
      </p>
      <div className="flex flex-wrap gap-2">
        <Link href="/hr/tin-tuyen-dung" className={buttonVariants({ variant: "outline", size: "sm" })}>
          ← Về danh sách tin tuyển dụng
        </Link>
        <Link href="/hr/tin-tuyen-dung/moi" className={buttonVariants({ size: "sm" })}>
          Tạo JD mới
        </Link>
      </div>
    </PageShell>
  );
}
