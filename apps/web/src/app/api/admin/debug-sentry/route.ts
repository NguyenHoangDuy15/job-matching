import * as Sentry from "@sentry/nextjs";
import { NextResponse } from "next/server";
import { getSession } from "@/lib/auth";

// S7-T05: Endpoint phát lỗi thử có kiểm soát lên Sentry để kiểm chứng alert.
// Chỉ quản trị viên đang hoạt động mới gọi được (POST), không cache.

const NO_STORE = { "Cache-Control": "private, no-store" };

export async function POST() {
  const session = await getSession();
  if (!session) {
    return NextResponse.json({ error: "Bạn cần đăng nhập." }, { status: 401, headers: NO_STORE });
  }
  if (session.role !== "admin" || session.status !== "active") {
    return NextResponse.json(
      { error: "Chỉ quản trị viên đang hoạt động mới có quyền phát lỗi thử Sentry." },
      { status: 403, headers: NO_STORE },
    );
  }

  const eventId = Sentry.captureException(new Error("S7-T05 controlled Web Sentry test error"));
  await Sentry.flush(2000);

  return NextResponse.json(
    {
      ok: true,
      sentryEnabled: Boolean((process.env.SENTRY_DSN ?? process.env.NEXT_PUBLIC_SENTRY_DSN ?? "").trim()),
      eventId,
      release:
        process.env.SENTRY_RELEASE ??
        process.env.NEXT_PUBLIC_SENTRY_RELEASE ??
        process.env.GITHUB_SHA ??
        "dev",
    },
    { status: 200, headers: NO_STORE },
  );
}
