import { NextResponse } from "next/server";

// S7-T05: Health check nhẹ cho UptimeRobot / Better Stack. Không gọi DB, không trả secret.
export async function GET() {
  return NextResponse.json(
    {
      ok: true,
      service: "web",
      environment:
        process.env.SENTRY_ENVIRONMENT ??
        process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT ??
        process.env.NODE_ENV ??
        "development",
      release:
        process.env.SENTRY_RELEASE ??
        process.env.NEXT_PUBLIC_SENTRY_RELEASE ??
        process.env.GITHUB_SHA ??
        "dev",
    },
    { status: 200, headers: { "Cache-Control": "no-store" } },
  );
}
