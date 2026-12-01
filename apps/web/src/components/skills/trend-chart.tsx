"use client";

import { useId, useState } from "react";
import { weekLabel, type SkillWeekRow } from "@/lib/skill-hot";
import { deltaText, shareText, trendInfo } from "@/lib/skill-trends";

const W = 640;
const H = 240;
const PAD = { top: 16, right: 64, bottom: 28, left: 44 };

/** Mốc trục dọc "đẹp" (bội của 5 / 10 điểm %) phủ hết khoảng tin cậy. */
function yTicks(max: number): number[] {
  const step = max > 0.4 ? 0.1 : max > 0.15 ? 0.05 : max > 0.06 ? 0.02 : 0.01;
  const top = Math.max(step, Math.ceil(max / step) * step);
  const out: number[] = [];
  for (let v = 0; v <= top + 1e-9; v += step) out.push(Math.round(v * 1000) / 1000);
  return out;
}

/**
 * Xu hướng Share của một kỹ năng theo tuần (S6-H05): một chuỗi nên không cần chú giải (tiêu đề ghi tên).
 * Đường 2px + dải khoảng tin cậy Wilson 95% cùng màu nhạt, chấm có viền nền, lưới mảnh, giá trị ở cuối.
 * Rê chuột / phím mũi tên: tooltip từng tuần. Có bảng số cho người không xem được biểu đồ.
 */
export function TrendChart({ series, skill, family }: { series: SkillWeekRow[]; skill: string; family: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const titleId = useId();

  if (series.length === 0) {
    return <p className="text-sm text-muted-foreground">Kỹ năng này chưa đủ 10 tin trong các tuần có số liệu.</p>;
  }

  const ticks = yTicks(Math.max(...series.map((r) => r.ci_high)));
  const yMax = ticks[ticks.length - 1];
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (series.length === 1 ? innerW / 2 : (i / (series.length - 1)) * innerW);
  const y = (v: number) => PAD.top + innerH - (v / yMax) * innerH;
  const line = series.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(r.share).toFixed(1)}`).join(" ");
  const band =
    series.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(r.ci_high).toFixed(1)}`).join(" ") +
    " " +
    [...series]
      .map((r, i) => ({ r, i }))
      .reverse()
      .map(({ r, i }) => `L${x(i).toFixed(1)},${y(r.ci_low).toFixed(1)}`)
      .join(" ") +
    " Z";
  const last = series[series.length - 1];
  const h = hover != null ? series[hover] : null;
  const colW = series.length === 1 ? innerW : innerW / (series.length - 1);

  return (
    <figure className="grid gap-2">
      <figcaption id={titleId} className="text-sm">
        <b>{skill}</b>: tỉ lệ tin {family === "Mọi nhóm nghề" ? "" : `nhóm ${family} `}có yêu cầu kỹ năng, theo tuần
        <span className="text-muted-foreground"> · dải nhạt = khoảng tin cậy 95%</span>
      </figcaption>
      <div className="relative">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="h-auto w-full text-primary"
          role="img"
          aria-labelledby={titleId}
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") setHover((v) => Math.min(series.length - 1, (v ?? -1) + 1));
            if (e.key === "ArrowLeft") setHover((v) => Math.max(0, (v ?? series.length) - 1));
            if (e.key === "Escape") setHover(null);
          }}
          onBlur={() => setHover(null)}
          onMouseLeave={() => setHover(null)}
        >
          {ticks.map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} className="stroke-border" strokeWidth={1} />
              <text x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[11px]">
                {Math.round(t * 100)}%
              </text>
            </g>
          ))}
          {series.map((r, i) => (
            <text key={r.week_start} x={x(i)} y={H - 8} textAnchor="middle" className="fill-muted-foreground text-[11px]">
              {weekLabel(r.week_start)}
            </text>
          ))}
          {series.length > 1 && <path d={band} fill="currentColor" opacity={0.12} />}
          {h && hover != null && (
            <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + innerH} className="stroke-muted-foreground" strokeWidth={1} />
          )}
          {series.length > 1 && (
            <path d={line} fill="none" stroke="currentColor" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          )}
          {series.map((r, i) => (
            <circle
              key={r.week_start}
              cx={x(i)}
              cy={y(r.share)}
              r={i === series.length - 1 || i === hover ? 5 : 4}
              fill="currentColor"
              className="stroke-background"
              strokeWidth={2}
            />
          ))}
          <text x={x(series.length - 1) + 10} y={y(last.share)} dy="0.32em" className="fill-foreground text-[12px] font-semibold">
            {shareText(last.share)}
          </text>
          {/* Vùng bắt chuột rộng hơn chấm: mỗi tuần một cột */}
          {series.map((r, i) => (
            <rect
              key={r.week_start}
              x={x(i) - colW / 2}
              y={PAD.top}
              width={colW}
              height={innerH}
              fill="transparent"
              onMouseEnter={() => setHover(i)}
            />
          ))}
        </svg>
        {h && hover != null && (
          <div
            role="status"
            className="pointer-events-none absolute top-1 z-10 w-56 rounded-md border bg-background p-2 text-xs shadow-md"
            style={{ left: `clamp(0px, calc(${(x(hover) / W) * 100}% - 7rem), calc(100% - 14rem))` }}
          >
            <p className="font-medium">Tuần {weekLabel(h.week_start, true)}</p>
            <p>
              <b className="tabular-nums">{shareText(h.share)}</b> tin ({h.volume.toLocaleString("vi-VN")} /{" "}
              {h.n_open.toLocaleString("vi-VN")})
            </p>
            <p className="text-muted-foreground">
              Khoảng tin cậy 95%: {shareText(h.ci_low)} – {shareText(h.ci_high)}
            </p>
            {deltaText(h.delta_share) && (
              <p>
                So tuần trước: {deltaText(h.delta_share)} · {trendInfo(h.trend_label).label}
              </p>
            )}
          </div>
        )}
      </div>
      <details className="text-xs">
        <summary className="cursor-pointer text-primary">Xem bảng số</summary>
        <table className="mt-2 w-full max-w-xl border-collapse text-left">
          <thead>
            <tr className="border-b text-muted-foreground">
              <th className="py-1 pr-2 font-medium">Tuần</th>
              <th className="py-1 pr-2 text-right font-medium">Tỉ lệ</th>
              <th className="py-1 pr-2 text-right font-medium">Số tin</th>
              <th className="py-1 pr-2 text-right font-medium">Khoảng tin cậy 95%</th>
              <th className="py-1 font-medium">Xu hướng</th>
            </tr>
          </thead>
          <tbody>
            {series.map((r) => (
              <tr key={r.week_start} className="border-b last:border-0">
                <td className="py-1 pr-2">{weekLabel(r.week_start, true)}</td>
                <td className="py-1 pr-2 text-right tabular-nums">{shareText(r.share)}</td>
                <td className="py-1 pr-2 text-right tabular-nums">
                  {r.volume.toLocaleString("vi-VN")} / {r.n_open.toLocaleString("vi-VN")}
                </td>
                <td className="py-1 pr-2 text-right tabular-nums">
                  {shareText(r.ci_low)} – {shareText(r.ci_high)}
                </td>
                <td className="py-1">{trendInfo(r.trend_label).label}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
