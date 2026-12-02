// S6-D06 · US-24: báo API chạy worker đọc lô CV NGAY khi HR tải xong lô hoặc bấm "Thử lại" file lỗi.
// Worker chạy bằng GitHub Actions; không gọi thì CV vẫn trong hàng đợi và được lượt chạy định kỳ
// (5 phút) xử lý, nên lỗi ở đây KHÔNG chặn giao diện: chỉ trả kết quả để hiện / ghi nhận.
import { MATCH_API_URL } from "../match-source.ts";

export type CvParseTriggerResult =
  | { ok: true; dispatched: boolean; reason?: string; queued?: number }
  | { ok: false; status: number | null; error: string };

export const CV_PARSE_TRIGGER_TIMEOUT_MS = 10_000;

export async function requestCvParse(
  batchId: string,
  token: string,
  opts: { apiUrl?: string; fetchImpl?: typeof fetch; timeoutMs?: number } = {},
): Promise<CvParseTriggerResult> {
  const apiUrl = opts.apiUrl ?? MATCH_API_URL;
  const doFetch = opts.fetchImpl ?? fetch;
  if (!apiUrl) return { ok: false, status: null, error: "api_not_configured" };
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), opts.timeoutMs ?? CV_PARSE_TRIGGER_TIMEOUT_MS);
  try {
    const res = await doFetch(`${apiUrl}/hr/cv-batches/${encodeURIComponent(batchId)}/process`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      signal: ctrl.signal,
    });
    const body = (await res.json().catch(() => null)) as {
      dispatched?: boolean;
      reason?: string;
      queued?: number;
      error?: string;
    } | null;
    if (!res.ok) return { ok: false, status: res.status, error: body?.error ?? "http_error" };
    return { ok: true, dispatched: Boolean(body?.dispatched), reason: body?.reason, queued: body?.queued };
  } catch {
    return { ok: false, status: null, error: "network_error" };
  } finally {
    clearTimeout(timer);
  }
}
