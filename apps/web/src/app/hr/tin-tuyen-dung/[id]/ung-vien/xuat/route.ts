import { NextResponse, type NextRequest } from "next/server";
import { getSession } from "@/lib/auth";
import { parseJobId } from "@/lib/hr/jd-parse";
import {
  buildShortlistCsv,
  buildShortlistXlsx,
  selectShortlistRows,
  shortlistFilename,
  type ShortlistExportRow,
} from "@/lib/hr/shortlist-export";
import { createClient } from "@/lib/supabase/server";

// S6-T06 · US-26: Xuất danh sách ứng viên Shortlist thuộc JD/công ty hiện tại (CSV UTF-8 BOM hoặc XLSX).
// - Chỉ xuất các dòng review_status = 'shortlist', đúng thứ tự rank.
// - Chống CSV/Excel formula injection; tên file không chứa dữ liệu nhạy cảm.
// - Không cache, kiểm tra session HR + RLS công ty.

const SECURITY_HEADERS = {
  "Cache-Control": "private, no-store",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
};

function plainText(body: string, status: number) {
  return new NextResponse(body, {
    status,
    headers: { ...SECURITY_HEADERS, "Content-Type": "text/plain; charset=utf-8" },
  });
}

export async function GET(
  request: NextRequest,
  ctx: RouteContext<"/hr/tin-tuyen-dung/[id]/ung-vien/xuat">,
) {
  const session = await getSession();
  if (!session) return plainText("Bạn cần đăng nhập để xuất danh sách ứng viên.", 401);
  if (session.role !== "hr" || session.status !== "active") {
    return plainText("Chỉ tài khoản nhà tuyển dụng đang hoạt động mới có quyền xuất shortlist.", 403);
  }

  const { id } = await ctx.params;
  const jobId = parseJobId(id);
  if (jobId === null) {
    return plainText("Không tìm thấy tin tuyển dụng.", 404);
  }

  const rawFmt = (request.nextUrl.searchParams.get("dinh-dang") ?? "xlsx").toLowerCase();
  if (rawFmt !== "csv" && rawFmt !== "xlsx") {
    return plainText("Định dạng không hợp lệ (chỉ hỗ trợ csv hoặc xlsx).", 400);
  }

  const api = (await createClient()).schema("api");
  const { error: jobErr } = await api.rpc("hr_get_job", { p_job_id: jobId });
  if (jobErr) {
    if (jobErr.code === "P0002") return plainText("Không tìm thấy tin tuyển dụng hoặc thuộc công ty khác.", 404);
    if (jobErr.code === "42501") return plainText("Bạn không có quyền xuất shortlist cho tin này.", 403);
    return plainText("Chưa kiểm tra được quyền truy cập, hãy thử lại.", 503);
  }

  const { data, error } = await api
    .from("v_hr_ranked_candidates")
    .select(
      "cv_id, rank, display_name, target_title, score_h, k, m, e, x, years_exp, " +
        "explanation, review_status, review_note",
    )
    .eq("job_id", jobId)
    .eq("review_status", "shortlist")
    .order("rank", { ascending: true })
    .returns<ShortlistExportRow[]>();

  if (error) {
    return plainText("Chưa tải được danh sách shortlist, hãy thử lại.", 503);
  }

  const shortlist = selectShortlistRows(data ?? []);
  if (shortlist.length === 0) {
    return plainText("Chưa có ứng viên nào trong Shortlist để xuất.", 404);
  }

  const filename = shortlistFilename(jobId, rawFmt);
  if (rawFmt === "csv") {
    const csv = buildShortlistCsv(shortlist);
    return new NextResponse(csv, {
      status: 200,
      headers: {
        ...SECURITY_HEADERS,
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": `attachment; filename="${filename}"`,
      },
    });
  }

  const xlsx = buildShortlistXlsx(shortlist);
  const body = xlsx.buffer.slice(xlsx.byteOffset, xlsx.byteOffset + xlsx.byteLength) as ArrayBuffer;
  return new NextResponse(body, {
    status: 200,
    headers: {
      ...SECURITY_HEADERS,
      "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "Content-Disposition": `attachment; filename="${filename}"`,
    },
  });
}
