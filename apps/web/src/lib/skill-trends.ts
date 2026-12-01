// Nhãn xu hướng kỹ năng cho trang "Kỹ năng hot" (S6-H02 · US-27). Mã nhãn do mart.refresh_skill_weekly tính
// (db/migrations/0029_skill_weekly_wilson.sql) từ khoảng tin cậy Wilson 95% của Share hai tuần liền nhau.
// Import có đuôi .ts để `node --test` chạy được.

export type TrendCode = "up" | "down" | "stable" | "insufficient";

export type TrendInfo = {
  /** Nhãn hiện trên trang (AC: Đang tăng / Đang giảm / Chưa đủ bằng chứng). */
  label: string;
  /** Giải thích khi rê chuột: vì sao có nhãn này. */
  hint: string;
  tone: "up" | "down" | "neutral";
};

/**
 * up / down: khoảng tin cậy hai tuần không chồng nhau. stable: chồng nhau, tức thay đổi nằm trong sai số
 * nên chưa đủ bằng chứng nói có tăng giảm. insufficient: tuần này hoặc tuần trước có dưới 10 tin.
 */
export function trendInfo(code: string): TrendInfo {
  if (code === "up") {
    return { label: "Đang tăng", hint: "Tỉ lệ tuần này cao hơn tuần trước, vượt khỏi sai số thống kê (Wilson 95%).", tone: "up" };
  }
  if (code === "down") {
    return { label: "Đang giảm", hint: "Tỉ lệ tuần này thấp hơn tuần trước, vượt khỏi sai số thống kê (Wilson 95%).", tone: "down" };
  }
  if (code === "stable") {
    return { label: "Chưa đủ bằng chứng", hint: "Thay đổi so với tuần trước còn nằm trong sai số, chưa thể nói là tăng hay giảm.", tone: "neutral" };
  }
  return { label: "Chưa đủ bằng chứng", hint: "Tuần này hoặc tuần trước có dưới 10 tin yêu cầu kỹ năng này, chưa đủ để so.", tone: "neutral" };
}

/** "+2,0 điểm %" / "−1,5 điểm %" / "0,0 điểm %" từ ΔShare (0–1); null khi chưa so được. */
export function deltaText(delta: number | null | undefined): string | null {
  if (delta == null || Number.isNaN(delta)) return null;
  const pp = Math.round(delta * 1000) / 10;
  const abs = Math.abs(pp).toLocaleString("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return `${pp > 0 ? "+" : pp < 0 ? "−" : ""}${abs} điểm %`;
}

/** "28,0%" từ Share (0–1). */
export function shareText(share: number): string {
  return `${(Math.round(share * 1000) / 10).toLocaleString("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`;
}
