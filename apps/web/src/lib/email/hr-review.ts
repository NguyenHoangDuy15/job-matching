// Email báo kết quả duyệt yêu cầu nhà tuyển dụng (S5-T03), gửi qua Resend REST API.
// Không đánh dấu "use server": module chỉ được import từ server action.

export type HrReviewEmailInput = {
  approve: boolean;
  companyName: string;
  fullName?: string | null;
  note?: string | null;
  /** Origin của site, ví dụ https://jobmatch.vn — dùng để dựng link vào /hr. */
  siteUrl: string;
};

export type EmailContent = { subject: string; html: string; text: string };

export type SendResult = { ok: true; id?: string } | { ok: false; skipped?: boolean; error: string };

const ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

export function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (ch) => ESCAPES[ch]);
}

function greeting(fullName?: string | null): string {
  const name = fullName?.trim();
  return name ? `Chào ${name},` : "Chào bạn,";
}

export function buildHrReviewEmail(input: HrReviewEmailInput): EmailContent {
  const company = input.companyName.trim();
  const note = input.note?.trim() ?? "";
  const hello = greeting(input.fullName);
  const hrUrl = `${input.siteUrl.replace(/\/+$/, "")}/hr`;

  if (input.approve) {
    const subject = `Yêu cầu nhà tuyển dụng của ${company} đã được duyệt`;
    const lines = [
      hello,
      "",
      `Yêu cầu tài khoản nhà tuyển dụng cho công ty ${company} đã được duyệt.`,
      "Đăng nhập lại (hoặc bấm “Kiểm tra lại”) để mở khu vực nhà tuyển dụng:",
      hrUrl,
    ];
    if (note) lines.push("", `Ghi chú của quản trị viên: ${note}`);
    lines.push("", "JobMatch");

    const html = [
      `<p>${escapeHtml(hello)}</p>`,
      `<p>Yêu cầu tài khoản nhà tuyển dụng cho công ty <strong>${escapeHtml(company)}</strong> đã được duyệt.</p>`,
      `<p>Đăng nhập lại (hoặc bấm “Kiểm tra lại”) để mở khu vực nhà tuyển dụng: <a href="${escapeHtml(hrUrl)}">${escapeHtml(hrUrl)}</a></p>`,
      note ? `<p>Ghi chú của quản trị viên: ${escapeHtml(note)}</p>` : "",
      "<p>JobMatch</p>",
    ].join("\n");

    return { subject, html, text: lines.join("\n") };
  }

  const subject = `Yêu cầu nhà tuyển dụng của ${company} chưa được duyệt`;
  const reason = note || "Quản trị viên không để lại ghi chú.";
  const text = [
    hello,
    "",
    `Rất tiếc, yêu cầu tài khoản nhà tuyển dụng cho công ty ${company} chưa được duyệt.`,
    `Lý do: ${reason}`,
    "",
    "Bạn có thể cập nhật thông tin và gửi lại yêu cầu.",
    "",
    "JobMatch",
  ].join("\n");
  const html = [
    `<p>${escapeHtml(hello)}</p>`,
    `<p>Rất tiếc, yêu cầu tài khoản nhà tuyển dụng cho công ty <strong>${escapeHtml(company)}</strong> chưa được duyệt.</p>`,
    `<p>Lý do: ${escapeHtml(reason)}</p>`,
    "<p>Bạn có thể cập nhật thông tin và gửi lại yêu cầu.</p>",
    "<p>JobMatch</p>",
  ].join("\n");

  return { subject, html, text };
}

/** Gửi email qua Resend. Không ném lỗi: trả kết quả để caller chỉ log và báo admin. */
export async function sendHrReviewEmail(
  to: string,
  input: HrReviewEmailInput,
  env: { apiKey?: string; from?: string } = {
    apiKey: process.env.RESEND_API_KEY,
    from: process.env.RESEND_FROM,
  },
  fetchImpl: typeof fetch = fetch,
): Promise<SendResult> {
  if (!env.apiKey || !env.from) {
    return { ok: false, skipped: true, error: "Chưa cấu hình RESEND_API_KEY / RESEND_FROM." };
  }
  const content = buildHrReviewEmail(input);
  try {
    const res = await fetchImpl("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${env.apiKey}`, "Content-Type": "application/json" },
      body: JSON.stringify({ from: env.from, to, ...content }),
      signal: AbortSignal.timeout(10_000),
    });
    if (!res.ok) {
      const body = await res.text().catch(() => "");
      return { ok: false, error: `Resend trả ${res.status}: ${body.slice(0, 300)}` };
    }
    const data = (await res.json().catch(() => ({}))) as { id?: string };
    return { ok: true, id: data.id };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}
