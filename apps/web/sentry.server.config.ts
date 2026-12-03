import * as Sentry from "@sentry/nextjs";
import { clampTraceSampleRate, scrubSentryEvent } from "./src/lib/observability/sentry-scrub";

const dsn = (process.env.SENTRY_DSN ?? process.env.NEXT_PUBLIC_SENTRY_DSN ?? "").trim();

if (dsn) {
  Sentry.init({
    dsn,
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
    tracesSampleRate: clampTraceSampleRate(process.env.SENTRY_TRACES_SAMPLE_RATE),
    beforeSend(event) {
      return scrubSentryEvent(event as unknown as Record<string, unknown>) as unknown as typeof event;
    },
  });
}
