"use client";

import Link from "next/link";
import { Fragment, useState } from "react";
import {
  cvFallback,
  GAP_GROUP_INFO,
  gapCounts,
  gapGroups,
  highlightParts,
  nextStep,
  sectionLabel,
  shareText,
  weakReason,
  type GapItem,
  type SkillGap,
} from "@/lib/skill-gap";
import { cn } from "@/lib/utils";

/**
 * Bảng kỹ năng 3 nhóm (S5-H03 · US-21 · wireframe_match_jd màn 3): Còn thiếu → Chưa thể hiện rõ → Có bằng chứng,
 * bắt buộc còn thiếu luôn ở đầu, đoạn trích JD – CV song song (tên kỹ năng tô vàng), % thị trường, việc nên làm.
 * Desktop: bảng; mobile: mỗi kỹ năng một thẻ (JD trên, CV dưới).
 */
export function SkillGapTable({ gap, cvId }: { gap: SkillGap; cvId: string }) {
  const [onlyRequired, setOnlyRequired] = useState(false);
  const counts = gapCounts(gap);
  const groups = gapGroups(gap, onlyRequired);
  const family = [...gap.missing, ...gap.weak, ...gap.strong].find((s) => s.market_family)?.market_family ?? null;
  const addHref = `/ho-so/${cvId}/xac-nhan`;

  if (counts.all === 0) {
    return (
      <section aria-labelledby="gap-title" className="grid gap-2 rounded-lg border p-4">
        <h2 id="gap-title" className="text-lg font-semibold">
          So kỹ năng JD với CV
        </h2>
        <p className="text-sm text-muted-foreground">
          JD không nêu kỹ năng nào trong từ điển nên chưa so được từng kỹ năng. Thử dán đủ phần Yêu cầu của JD.
        </p>
      </section>
    );
  }

  return (
    <section aria-labelledby="gap-title" className="grid gap-3 rounded-lg border p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h2 id="gap-title" className="text-lg font-semibold">
          So kỹ năng JD với CV
        </h2>
        <span className="text-xs text-muted-foreground">bắt buộc còn thiếu luôn ở đầu</span>
        <div role="group" aria-label="Lọc kỹ năng" className="ml-auto flex gap-1 text-xs">
          <FilterChip on={!onlyRequired} onClick={() => setOnlyRequired(false)}>
            Tất cả {counts.all}
          </FilterChip>
          <FilterChip on={onlyRequired} onClick={() => setOnlyRequired(true)}>
            Chỉ bắt buộc {counts.required}
          </FilterChip>
        </div>
      </div>

      {/* Desktop: bảng */}
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b text-left text-xs text-muted-foreground">
              <th className="w-40 py-2 pr-3 font-medium">Kỹ năng</th>
              <th className="w-24 py-2 pr-3 font-medium">JD yêu cầu</th>
              <th className="py-2 pr-3 font-medium">Trong JD</th>
              <th className="py-2 pr-3 font-medium">Trong CV của bạn</th>
              <th className="w-32 py-2 pr-3 font-medium">Thị trường{family ? ` (${family})` : ""}</th>
              <th className="w-48 py-2 font-medium">Làm gì tiếp</th>
            </tr>
          </thead>
          <tbody>
            {groups.map(({ group, items }) => (
              <Fragment key={group}>
                <tr className={cn("border-b", group === "missing" ? "bg-destructive/5 text-destructive" : "bg-muted/50")}>
                  <td colSpan={6} className="px-2 py-1.5 text-xs font-semibold">
                    {GAP_GROUP_INFO[group].title} ({items.length}): <span className="font-normal">{GAP_GROUP_INFO[group].hint}</span>
                  </td>
                </tr>
                {items.map((s) => (
                  <tr key={`${group}-${s.skill_id}`} className="border-b align-top last:border-0">
                    <td className="py-2 pr-3">
                      <SkillName item={s} />
                    </td>
                    <td className="py-2 pr-3">
                      <LevelTag level={s.level} />
                    </td>
                    <td className="py-2 pr-3">
                      <Snippet text={s.jd_snippet} terms={[s.skill]} empty="Chưa có đoạn trích" />
                    </td>
                    <td className="py-2 pr-3">
                      <CvCell item={s} />
                    </td>
                    <td className="py-2 pr-3">
                      <ShareBar share={s.market_share} />
                    </td>
                    <td className="py-2 text-xs">
                      <NextStep item={s} addHref={addHref} />
                    </td>
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>

      {/* Mobile: thẻ */}
      <div className="grid gap-4 md:hidden">
        {groups.map(({ group, items }) => (
          <div key={group} className="grid gap-2">
            <h3 className={cn("text-sm font-semibold", group === "missing" && "text-destructive")}>
              {GAP_GROUP_INFO[group].title} ({items.length})
            </h3>
            {items.map((s) => (
              <div key={`${group}-${s.skill_id}`} className="grid gap-1.5 rounded-lg border p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <SkillName item={s} />
                  <LevelTag level={s.level} />
                  <span className="ml-auto">
                    <ShareBar share={s.market_share} />
                  </span>
                </div>
                <p className="text-xs text-muted-foreground">Trong JD</p>
                <Snippet text={s.jd_snippet} terms={[s.skill]} empty="Chưa có đoạn trích" />
                <p className="text-xs text-muted-foreground">Trong CV của bạn</p>
                <CvCell item={s} />
                <div className="text-xs">
                  <NextStep item={s} addHref={addHref} />
                </div>
              </div>
            ))}
          </div>
        ))}
      </div>

      <p className="text-xs text-muted-foreground">
        % thị trường = tỉ lệ tin đang mở{family ? ` nhóm ${family}` : ""} có yêu cầu kỹ năng (tuần gần nhất). Đoạn trích CV
        lấy từ văn bản đã che thông tin cá nhân.
      </p>
    </section>
  );
}

function FilterChip({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={cn("rounded-full border px-2.5 py-0.5", on ? "border-foreground bg-foreground text-background" : "hover:bg-muted")}
    >
      {children}
    </button>
  );
}

function SkillName({ item: s }: { item: GapItem }) {
  const reason = s.group === "weak" ? weakReason(s) : null;
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <b>{s.skill}</b>
      {reason && <span className="rounded-full border border-dashed border-foreground/50 px-1.5 text-xs leading-5">{reason}</span>}
    </span>
  );
}

function LevelTag({ level }: { level: "required" | "preferred" }) {
  return level === "required" ? (
    <span className="rounded border border-destructive/70 px-1.5 text-xs font-medium text-destructive">bắt buộc</span>
  ) : (
    <span className="rounded border px-1.5 text-xs text-muted-foreground">ưu tiên</span>
  );
}

function Snippet({ text, terms, empty }: { text: string | null | undefined; terms: (string | null | undefined)[]; empty: string }) {
  if (!text) return <span className="text-xs text-muted-foreground">{empty}</span>;
  return (
    <span className="text-sm italic">
      “
      {highlightParts(text, terms).map((p, i) =>
        p.hit ? (
          <mark key={i} className="rounded bg-yellow-200 px-0.5 not-italic dark:bg-yellow-700/60">
            {p.text}
          </mark>
        ) : (
          <Fragment key={i}>{p.text}</Fragment>
        ),
      )}
      ”
    </span>
  );
}

function CvCell({ item: s }: { item: GapItem }) {
  if (s.group === "missing" || !s.cv_snippet) {
    return <span className={cn("text-sm", s.group === "missing" && "text-muted-foreground")}>{cvFallback(s)}</span>;
  }
  const section = sectionLabel(s.cv_section);
  return (
    <span>
      <Snippet text={s.cv_snippet} terms={[s.skill, s.via]} empty="" />
      {section && <span className="ml-1 text-xs text-muted-foreground">({section})</span>}
    </span>
  );
}

function ShareBar({ share }: { share: number | null | undefined }) {
  const text = shareText(share);
  if (!text || share == null) return <span className="text-xs text-muted-foreground">—</span>;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs tabular-nums" title="Tỉ lệ tin đang mở có yêu cầu kỹ năng này">
      <span aria-hidden className="h-2 w-14 overflow-hidden rounded-full bg-muted">
        <span className="block h-full rounded-full bg-foreground/60" style={{ width: `${Math.min(100, Math.round(share * 100))}%` }} />
      </span>
      {text}
    </span>
  );
}

function NextStep({ item, addHref }: { item: GapItem; addHref: string }) {
  const step = nextStep(item);
  if (!step) return null;
  return step.link ? (
    <Link href={addHref} className="text-primary underline underline-offset-2">
      {step.text}
    </Link>
  ) : (
    <span className="text-muted-foreground">{step.text}</span>
  );
}
