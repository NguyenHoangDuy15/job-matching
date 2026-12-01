"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";
import { hotHref, JOB_FAMILIES, weekLabel, type HotParams } from "@/lib/skill-hot";

/**
 * Bộ lọc trang Kỹ năng hot (S6-H05): nhóm nghề, tuần, có tính kỹ năng mềm / ngoại ngữ không.
 * Đổi là ghi lên URL ngay (số liệu tổng hợp, không tốn lượt gọi API như Việc phù hợp).
 * Đổi nhóm nghề / tuần thì bỏ kỹ năng đang chọn để biểu đồ lấy kỹ năng đứng đầu mới.
 */
export function HotFilters({
  params,
  week,
  weeks,
  canFilterSoft,
}: {
  /** Lựa chọn gốc trên URL (giá trị mặc định không ghi lên URL). */
  params: HotParams;
  /** Tuần đang hiện (tuần trên URL nếu có số liệu, không thì tuần mới nhất). */
  week: string;
  weeks: string[];
  /** false khi view chưa có cột kind (migration 0031 chưa chạy). */
  canFilterSoft: boolean;
}) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const go = (next: Partial<HotParams>) => start(() => router.push(hotHref({ ...params, ...next }), { scroll: false }));

  return (
    <div role="group" aria-label="Lọc kỹ năng" aria-busy={pending} className="flex flex-wrap items-end gap-x-5 gap-y-3 text-sm">
      <label className="grid gap-1">
        <span className="font-medium">Nhóm nghề</span>
        <select
          className="h-8 rounded-lg border border-input bg-background px-2"
          value={params.family}
          onChange={(e) => go({ family: Number(e.target.value), skill: null })}
        >
          {JOB_FAMILIES.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
            </option>
          ))}
        </select>
      </label>
      <label className="grid gap-1">
        <span className="font-medium">Tuần</span>
        <select
          className="h-8 rounded-lg border border-input bg-background px-2"
          value={week}
          onChange={(e) => go({ week: e.target.value === weeks[0] ? null : e.target.value, skill: null })}
        >
          {weeks.map((w, i) => (
            <option key={w} value={w}>
              {weekLabel(w, true)}
              {i === 0 ? " (mới nhất)" : ""}
            </option>
          ))}
        </select>
      </label>
      {canFilterSoft && (
        <label className="flex h-8 items-center gap-2">
          <input
            type="checkbox"
            className="size-4 accent-primary"
            checked={params.soft}
            onChange={(e) => go({ soft: e.target.checked, skill: null })}
          />
          Tính cả kỹ năng mềm, ngoại ngữ
        </label>
      )}
      {pending && <span className="h-8 content-center text-xs text-muted-foreground">Đang tải…</span>}
    </div>
  );
}
