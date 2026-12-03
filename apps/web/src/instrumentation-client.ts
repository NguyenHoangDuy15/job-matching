import * as Sentry from "@sentry/nextjs";
import { clampTraceSampleRate, scrubSentryEvent } from "@/lib/observability/sentry-scrub";

const dsn = (process.env.NEXT_PUBLIC_SENTRY_DSN ?? "").trim();

if (dsn) {
  Sentry.init({
    dsn,
    environment:
      process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT ?? process.env.NODE_ENV ?? "development",
    release: process.env.NEXT_PUBLIC_SENTRY_RELEASE ?? "dev",
    tracesSampleRate: clampTraceSampleRate(process.env.NEXT_PUBLIC_SENTRY_TRACES_SAMPLE_RATE),
    // Tuyệt đối không bật Session Replay ghi input; mọi PII đều được lọc qua beforeSend (S7-T05)
    beforeSend(event) {
      return scrubSentryEvent(event as unknown as Record<string, unknown>) as unknown as typeof event;
    },
  });
}

export const onRouterTransitionStart = Sentry.captureRouterTransitionStart;
