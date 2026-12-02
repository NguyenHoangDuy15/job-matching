import { NextResponse, type NextRequest } from "next/server";
import { getSession } from "@/lib/auth";
import { CV_BUCKET, isUuid } from "@/lib/cv";
import { CV_SIGNED_URL_TTL, cvDownloadName } from "@/lib/cv-original";
import type { CandidateDetailPayload } from "@/lib/hr/candidate-detail";
import { parseJobId } from "@/lib/hr/jd-parse";
import { createClient } from "@/lib/supabase/server";

// S6-T05 · US-25: Xem / tải file CV gốc của ứng viên cho HR.
// Kiểm tra session HR + RLS qua api.hr_get_candidate_detail(job_id, cv_id),
// tạo signed URL mới với TTL 300 giây (5 phút), trả 303 + Cache-Control: no-store.
// Không lưu signed URL vào DB hoặc log. HR công ty khác nhận 404/403.

const NO_STORE = {
  "Cache-Control": "private, no-store",
  "Referrer-Policy": "no-referrer",
};

function text(body: string, status: number) {
  return new NextResponse(body, {
    status,
    headers: { ...NO_STORE, "Content-Type": "text/plain; charset=utf-8" },
  });
}

export async function GET(
  request: NextRequest,
  ctx: RouteContext<"/hr/tin-tuyen-dung/[id]/ung-vien/[cvId]/tep">,
) {
  const session = await getSession();
  if (!session) return text("Bạn cần đăng nhập để xem CV ứng viên.", 401);
  if (session.role !== "hr" || session.status !== "active") {
    return text("Chỉ tài khoản nhà tuyển dụng đang hoạt động mới có quyền xem CV.", 403);
  }

  const { id, cvId } = await ctx.params;
  const jobId = parseJobId(id);
  if (jobId === null || !isUuid(cvId)) {
    return text("Không tìm thấy CV ứng viên.", 404);
  }

  const supabase = await createClient();
  const { data, error } = await supabase
    .schema("api")
    .rpc("hr_get_candidate_detail", { p_job_id: jobId, p_cv_id: cvId });

  if (error) {
    if (error.code === "P0002") return text("Không tìm thấy CV ứng viên hoặc CV thuộc công ty khác.", 404);
    if (error.code === "42501") return text("Bạn không có quyền xem CV này.", 403);
    return text("Chưa kiểm tra được quyền truy cập CV, hãy thử lại.", 503);
  }

  const detail = data as CandidateDetailPayload | null;
  const cand = detail?.candidate;
  if (!cand?.storage_path) return text("Không tìm thấy CV ứng viên.", 404);
  if (!cand.file_available) {
    return text("File CV gốc đã bị xóa theo chính sách lưu trữ dữ liệu.", 404);
  }

  const download = request.nextUrl.searchParams.get("tai") === "1";
  const signed = await supabase.storage
    .from(CV_BUCKET)
    .createSignedUrl(
      cand.storage_path,
      CV_SIGNED_URL_TTL,
      download ? { download: cvDownloadName(cand.original_name ?? cand.display_name, cand.mime) } : undefined,
    );

  if (signed.error || !signed.data?.signedUrl) {
    return text("File CV gốc hiện không còn trên hệ thống lưu trữ.", 404);
  }

  return NextResponse.redirect(signed.data.signedUrl, { status: 303, headers: NO_STORE });
}
