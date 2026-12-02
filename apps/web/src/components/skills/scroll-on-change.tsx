"use client";

import { useEffect, useRef } from "react";

// Next dựng lại trang khi đổi ?ky-nang=, nên giá trị trước phải nhớ ngoài component (theo từng khóa).
const last = new Map<string, string | null>();

/**
 * Điện thoại / màn hẹp (S7-H04): khung xu hướng nằm dưới danh sách 20 kỹ năng, bấm một kỹ năng thì
 * không thấy gì đổi. Khi `value` (kỹ năng chọn trên URL) đổi sang giá trị khác null so với lần hiện trước,
 * cuộn khung cha vào tầm nhìn. Lần mở trang đầu tiên và màn rộng (khung đã dính bên phải) không cuộn.
 */
export function ScrollOnChange({ id, value, maxWidth = 1023 }: { id: string; value: string | null; maxWidth?: number }) {
  const ref = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const changed = last.has(id) && last.get(id) !== value;
    last.set(id, value);
    if (!changed || value == null || !window.matchMedia(`(max-width: ${maxWidth}px)`).matches) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    ref.current?.parentElement?.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  }, [id, value, maxWidth]);

  return <span ref={ref} hidden />;
}
