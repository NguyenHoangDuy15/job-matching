"use client";

import * as Sentry from "@sentry/nextjs";
import { useEffect } from "react";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    Sentry.captureException(error);
  }, [error]);

  return (
    <html lang="vi">
      <body className="flex min-h-screen items-center justify-center bg-background p-6 text-foreground">
        <div className="grid max-w-md gap-4 rounded-lg border p-6 text-center">
          <h1 className="text-lg font-semibold">Đã xảy ra lỗi không mong muốn</h1>
          <p className="text-sm text-muted-foreground">
            Sự cố đã được ghi nhận để đội ngũ kỹ thuật kiểm tra. Bạn có thể thử tải lại trang.
          </p>
          <button
            type="button"
            onClick={() => reset()}
            className="mx-auto rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground"
          >
            Thử lại
          </button>
        </div>
      </body>
    </html>
  );
}
