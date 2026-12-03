import { withSentryConfig } from "@sentry/nextjs/config";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Tắt Cache Components: gần như mọi trang đều đọc cookie phiên đăng nhập, bật lên thì
  // phải bọc từng chỗ đọc phiên trong <Suspense>. Bật lại khi cần tối ưu (xem
  // node_modules/next/dist/docs/01-app/02-guides/authentication-with-cache-components.md).
  cacheComponents: false,
  images: {
    // Cloudflare Workers không có tối ưu ảnh mặc định của Next.js.
    unoptimized: true,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

const hasSentryUpload = Boolean(
  process.env.SENTRY_AUTH_TOKEN && process.env.SENTRY_ORG && process.env.SENTRY_PROJECT,
);

export default withSentryConfig(nextConfig, {
  org: process.env.SENTRY_ORG,
  project: process.env.SENTRY_PROJECT,
  authToken: process.env.SENTRY_AUTH_TOKEN,
  silent: true,
  telemetry: false,
  sourcemaps: {
    disable: !hasSentryUpload,
  },
});
