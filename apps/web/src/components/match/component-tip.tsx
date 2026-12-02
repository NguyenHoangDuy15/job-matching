"use client";

import { Info } from "lucide-react";
import { useCallback, useId, useLayoutEffect, useRef, useState } from "react";
import { BASE_WEIGHTS, COMPONENT_INFO, type ComponentKey } from "@/lib/match";
import { cn } from "@/lib/utils";
import { useDismiss } from "./use-dismiss";

const EDGE = 8; // px chừa với mép màn hình

/**
 * Nút ⓘ cạnh tên thành phần điểm K / M / E / X (S8-H01 · US-34): giải thích thành phần đó và trọng số gốc.
 * Hiện khi rê chuột hoặc focus bằng bàn phím; bấm / chạm thì ghim lại (điện thoại không có rê chuột).
 * Esc hoặc bấm ra ngoài thì đóng. Hộp được đẩy vào trong màn hình khi nút nằm sát mép (màn 375 px).
 * Nội dung nối với nút bằng aria-describedby nên trình đọc màn hình đọc được cả khi đang ẩn.
 */
export function ComponentTip({ k, className }: { k: ComponentKey; className?: string }) {
  const [hover, setHover] = useState(false);
  const [pinned, setPinned] = useState(false);
  const id = useId();
  const box = useRef<HTMLSpanElement>(null);
  const tip = useRef<HTMLSpanElement>(null);
  const show = hover || pinned;
  useDismiss(
    box,
    show,
    useCallback(() => {
      setHover(false);
      setPinned(false);
    }, []),
  );

  useLayoutEffect(() => {
    const el = tip.current;
    if (!show || !el) return;
    el.style.left = ""; // dời bằng left, không dùng transform: hộp dời bằng transform vẫn làm trang rộng ra
    const r = el.getBoundingClientRect();
    // clientWidth, không dùng innerWidth: trên điện thoại innerWidth nở theo chính phần tử đang tràn.
    const vw = document.documentElement.clientWidth;
    let dx = 0;
    if (r.right > vw - EDGE) dx = vw - EDGE - r.right;
    if (r.left + dx < EDGE) dx = EDGE - r.left;
    if (dx) el.style.left = `${Math.round(dx)}px`;
  }, [show]);

  const info = COMPONENT_INFO[k];
  return (
    <span
      ref={box}
      className={cn("relative inline-flex align-middle", className)}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
    >
      <button
        type="button"
        aria-label={`${k} · ${info.label} là gì?`}
        aria-describedby={id}
        aria-expanded={show}
        onClick={() => setPinned((p) => !p)}
        onFocus={() => setHover(true)}
        onBlur={() => setHover(false)}
        className="inline-flex size-4 items-center justify-center rounded-full text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <Info className="size-3.5" aria-hidden />
      </button>
      <span
        ref={tip}
        role="tooltip"
        id={id}
        className={cn(
          "absolute top-full left-0 z-20 mt-1 w-60 max-w-[calc(100vw-1rem)] rounded-md border bg-popover px-2.5 py-1.5 text-left text-xs leading-snug font-normal text-popover-foreground shadow-md",
          show ? "block" : "hidden",
        )}
      >
        <b className="font-semibold">
          {k} · {info.label}
        </b>{" "}
        ({BASE_WEIGHTS[k] > 0 ? `trọng số gốc ${Math.round(BASE_WEIGHTS[k] * 100)}%` : "không cộng vào điểm, chỉ để xem kỹ năng khớp / thiếu"}):{" "}
        {info.meaning}.
      </span>
    </span>
  );
}
