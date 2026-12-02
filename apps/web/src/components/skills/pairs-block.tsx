import Link from "next/link";
import { hotHref, type HotParams } from "@/lib/skill-hot";
import { liftText, pairSentence, type SkillPairRow } from "@/lib/skill-pairs";

/**
 * Khối "Kỹ năng hay đi cùng" (S6-H06): top 5 kỹ năng theo lift khi chọn một kỹ năng. Thanh ngang một màu theo lift,
 * con số ở đầu thanh, câu giải thích để lift không bị đọc thành "phổ biến". Bấm tên để xem kỹ năng đó.
 * Số liệu: tin đang mở hôm nay, mọi nhóm nghề (mart.skill_cooccurrence không chia theo nhóm nghề / tuần).
 */
export function PairsBlock({
  skill,
  pairs,
  params,
  unavailable,
}: {
  skill: string;
  pairs: SkillPairRow[];
  params: HotParams;
  /** true khi đọc api.v_skill_pairs lỗi. */
  unavailable: boolean;
}) {
  const max = Math.max(...pairs.map((p) => p.lift), 1);
  return (
    <section aria-labelledby="pairs-title" className="grid gap-2 border-t pt-3">
      <h3 id="pairs-title" className="text-sm font-semibold">
        Kỹ năng hay đi cùng {skill}
      </h3>
      {unavailable ? (
        <p className="text-xs text-muted-foreground">Chưa tải được số liệu kỹ năng đi cùng.</p>
      ) : pairs.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          Chưa có kỹ năng nào xuất hiện cùng {skill} trong ít nhất 10 tin đang mở.
        </p>
      ) : (
        <>
          <ol className="grid gap-2">
            {pairs.map((p) => (
              <li key={p.partner_id} className="grid gap-0.5 text-sm">
                <div className="flex items-baseline justify-between gap-3">
                  <Link href={hotHref({ ...params, skill: p.partner_id })} scroll={false} className="truncate font-medium hover:underline">
                    {p.partner}
                  </Link>
                  <span className="shrink-0 font-semibold tabular-nums" title={`Lift ${p.lift.toLocaleString("vi-VN")}`}>
                    {liftText(p.lift)}
                  </span>
                </div>
                <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
                  <span className="block h-full rounded-full bg-primary" style={{ width: `${(p.lift / max) * 100}%` }} />
                </span>
                <span className="text-xs text-muted-foreground">{pairSentence(p)}</span>
              </li>
            ))}
          </ol>
          <p className="text-xs text-muted-foreground">
            {liftText(pairs[0].lift)} = hai kỹ năng cùng xuất hiện nhiều gấp {liftText(pairs[0].lift).slice(1)} lần so với nếu không
            liên quan nhau. Chỉ tính cặp có ít nhất
            10 tin chung, trên {pairs[0].n_total.toLocaleString("vi-VN")} tin đang mở (mọi nhóm nghề).
          </p>
        </>
      )}
    </section>
  );
}
