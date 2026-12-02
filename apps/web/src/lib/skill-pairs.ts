// "Kỹ năng hay đi cùng" trên trang Kỹ năng hot (S6-H06 · US-27). Dữ liệu: api.v_skill_pairs (migration 0030):
// mỗi cặp kỹ năng có ≥ 10 tin đang mở chung, lift = n_ab × N / (n_skill × n_partner). Import có đuôi .ts.

export type SkillPairRow = {
  period_start: string;
  skill_id: string;
  skill: string;
  partner_id: string;
  partner: string;
  n_ab: number;
  n_skill: number;
  n_partner: number;
  n_total: number;
  lift: number;
  share_given_skill: number;
};

export const PAIRS_LIMIT = 5;

/**
 * Top kỹ năng đi cùng theo lift. Lift chạm trần (= N / n_skill) khi kỹ năng kia lần nào xuất hiện cũng đi cùng,
 * nên nhiều cặp bằng nhau: khi đó cặp có nhiều tin chung hơn (nhiều bằng chứng hơn) đứng trước, rồi theo tên.
 */
export function topPairs(rows: SkillPairRow[], limit = PAIRS_LIMIT): SkillPairRow[] {
  return [...rows]
    .sort((a, b) => b.lift - a.lift || b.n_ab - a.n_ab || a.partner.localeCompare(b.partner, "vi"))
    .slice(0, limit);
}

/** 5.304 → "×5,3": hay đi cùng gấp bao nhiêu lần so với nếu hai kỹ năng không liên quan. */
export function liftText(lift: number): string {
  return `×${(Math.round(lift * 10) / 10).toLocaleString("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`;
}

/** "7,7% tin Python cũng yêu cầu PyTorch (23 tin)". */
export function pairSentence(p: Pick<SkillPairRow, "skill" | "partner" | "share_given_skill" | "n_ab">): string {
  const pct = (Math.round(p.share_given_skill * 1000) / 10).toLocaleString("vi-VN", { maximumFractionDigits: 1 });
  return `${pct}% tin ${p.skill} cũng yêu cầu ${p.partner} (${p.n_ab.toLocaleString("vi-VN")} tin)`;
}
