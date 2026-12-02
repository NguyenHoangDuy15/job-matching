"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";
import { regionHref, type RegionParams } from "@/lib/region-salary";
import { JOB_FAMILIES } from "@/lib/skill-hot";

/** Lọc nhóm nghề trang Địa phương & lương (S7-H02): ghi lên URL ngay, giữ tỉnh đang mở. */
export function RegionFilters({ params }: { params: RegionParams }) {
  const router = useRouter();
  const [pending, start] = useTransition();
  return (
    <div role="group" aria-label="Lọc theo nhóm nghề" aria-busy={pending} className="flex items-end gap-3 text-sm">
      <label className="grid gap-1">
        <span className="font-medium">Nhóm nghề</span>
        <select
          className="h-8 rounded-lg border border-input bg-background px-2"
          value={params.family}
          onChange={(e) => start(() => router.push(regionHref({ ...params, family: Number(e.target.value) }), { scroll: false }))}
        >
          {JOB_FAMILIES.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
            </option>
          ))}
        </select>
      </label>
      {pending && <span className="h-8 content-center text-xs text-muted-foreground">Đang tải…</span>}
    </div>
  );
}
