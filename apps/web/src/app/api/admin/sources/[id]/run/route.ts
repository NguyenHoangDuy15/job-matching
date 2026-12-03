import { NextResponse } from "next/server";
import {
  adminSourceErrorMessage,
  dispatchCrawlWorkflow,
  parseSourceId,
} from "@/lib/admin/sources";
import { getSession } from "@/lib/auth";
import { hitRateLimit, ruleFor, type RateLimitRpc } from "@/lib/security/rate-limit";
import { createClient } from "@/lib/supabase/server";

// S7-T02 · US-31: Admin bấm "Chạy ngay" trên /admin/nguon.
// 1. Xác thực admin đang hoạt động ở server.
// 2. Kiểm tra đã cấu hình GITHUB_DISPATCH_TOKEN (chỉ ở server, không gửi xuống client).
// 3. Gọi api.admin_request_crawl(source_id) tạo dòng ops.crawl_runs (queued/manual) + chống trùng + audit.
// 4. Kích hoạt workflow_dispatch của .github/workflows/crawl-daily.yml kèm run_id.
// 5. Nếu dispatch lỗi, đánh dấu dòng queued sang failed bằng api.admin_fail_queued_crawl.

const NO_STORE = {
  "Cache-Control": "private, no-store",
  "Referrer-Policy": "no-referrer",
};

function json(body: Record<string, unknown>, status: number, extra: Record<string, string> = {}) {
  return NextResponse.json(body, { status, headers: { ...NO_STORE, ...extra } });
}

export async function POST(
  _request: Request,
  ctx: RouteContext<"/api/admin/sources/[id]/run">,
) {
  const session = await getSession();
  if (!session) return json({ error: "Bạn cần đăng nhập." }, 401);
  if (session.role !== "admin" || session.status !== "active") {
    return json({ error: "Chỉ quản trị viên đang hoạt động mới có quyền kích hoạt crawl." }, 403);
  }

  const { id } = await ctx.params;
  const sourceId = parseSourceId(id);
  if (sourceId === null) {
    return json({ error: "Mã nguồn không hợp lệ." }, 400);
  }

  const token = process.env.GITHUB_DISPATCH_TOKEN?.trim();
  if (!token) {
    return json(
      {
        error:
          "Máy chủ web chưa cấu hình GITHUB_DISPATCH_TOKEN (quyền actions:write) nên chưa thể kích hoạt GitHub Actions.",
      },
      503,
    );
  }

  const api = (await createClient()).schema("api");

  // Rate limit dùng chung theo admin (S7-T04): chống bấm dồn dập trước cả khi tạo crawl_run
  const decision = await hitRateLimit(
    (name, args) => api.rpc(name, args) as ReturnType<RateLimitRpc>,
    "admin_trigger",
    "",
    ruleFor("admin_trigger", process.env),
  );
  if (!decision.allowed) {
    return json(
      { error: "Bạn thao tác quá nhanh. Hãy thử lại sau ít giây." },
      429,
      { "Retry-After": String(decision.retryAfterS) },
    );
  }

  const { data, error } = await api.rpc("admin_request_crawl", { p_source_id: sourceId });
  if (error) {
    const mapped = adminSourceErrorMessage(error);
    return json({ error: mapped.message }, mapped.status);
  }

  const created = data as {
    run_id?: number | string;
    source_code?: string;
    source_name?: string;
    status?: string;
    started_at?: string;
  } | null;

  const runId = Number(created?.run_id);
  const sourceCode = created?.source_code ?? "";
  if (!Number.isSafeInteger(runId) || runId <= 0 || !sourceCode) {
    return json({ error: "Không nhận được mã lượt chạy từ database." }, 500);
  }

  const dispatched = await dispatchCrawlWorkflow({
    sourceCode,
    runId,
    token,
    repo: process.env.GITHUB_DISPATCH_REPO,
    ref: process.env.GITHUB_DISPATCH_REF,
    maxJobs: process.env.CRAWL_MANUAL_MAX_JOBS,
  });

  if (!dispatched.ok) {
    await api.rpc("admin_fail_queued_crawl", {
      p_run_id: runId,
      p_reason: dispatched.reason,
    });
    const status = dispatched.code === "not_configured" ? 503 : 502;
    return json({ error: dispatched.message, runId }, status);
  }

  return json(
    {
      ok: true,
      runId,
      sourceCode,
      sourceName: created?.source_name ?? sourceCode,
      status: "queued",
      workflowUrl: dispatched.workflowUrl,
    },
    202,
  );
}
