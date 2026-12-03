"use client";

import Script from "next/script";
import { useCallback, useEffect, useRef } from "react";

// Ô xác minh Cloudflare Turnstile (S7-T04). Tự chèn input ẩn `cf-turnstile-response` vào <form> chứa nó.
// Token chỉ dùng được một lần: đổi `resetSignal` (vd: state của server action) để tạo token mới.

type TurnstileApi = {
  render: (el: HTMLElement, opts: Record<string, unknown>) => string;
  reset: (id?: string) => void;
  remove: (id?: string) => void;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

const SCRIPT_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

export function TurnstileWidget({
  action,
  resetSignal,
}: {
  action: string;
  resetSignal?: unknown;
}) {
  const siteKey = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY;
  const holder = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | null>(null);

  const render = useCallback(() => {
    if (!siteKey || !holder.current || widgetId.current || !window.turnstile) return;
    widgetId.current = window.turnstile.render(holder.current, {
      sitekey: siteKey,
      action,
      theme: "auto",
      language: "vi",
    });
  }, [siteKey, action]);

  useEffect(() => {
    render();
    return () => {
      if (widgetId.current && window.turnstile) window.turnstile.remove(widgetId.current);
      widgetId.current = null;
    };
  }, [render]);

  useEffect(() => {
    if (widgetId.current && window.turnstile) window.turnstile.reset(widgetId.current);
  }, [resetSignal]);

  if (!siteKey) {
    return (
      <p className="text-xs text-muted-foreground" role="note">
        Chưa cấu hình NEXT_PUBLIC_TURNSTILE_SITE_KEY nên chưa có ô xác minh bảo mật.
      </p>
    );
  }

  return (
    <>
      <Script src={SCRIPT_SRC} strategy="afterInteractive" onReady={render} />
      <div ref={holder} className="min-h-[65px]" aria-label="Xác minh bảo mật" />
    </>
  );
}
