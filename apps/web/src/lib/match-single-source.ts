// Nơi trang Chấm độ khớp lấy kết quả (S5-H02). Hiện dùng dữ liệu mẫu đúng contract (lib/match-single-mock.ts).
// S5-H04 đổi sang POST ${NEXT_PUBLIC_CV_API_URL}/match/single-jd bằng JWT (body: toSingleJdBody trong
// lib/match-jd.ts), dùng chung bảng lỗi lib/match-errors.ts và timeout như lib/match-source.ts.
import type { JdInput } from "./match-jd.ts";
import type { MatchError } from "./match-errors.ts";
import type { SingleMatchResponse } from "./match-single.ts";
import { mockSingleMatch } from "./match-single-mock.ts";

export type SingleOutcome =
  | { ok: true; data: SingleMatchResponse; source: "mock" | "api"; elapsedMs: number }
  | { ok: false; error: MatchError };

const MOCK_DELAY_MS = 700;

export async function fetchSingleMatch(
  cvId: string,
  input: JdInput,
  opts: { signal?: AbortSignal; cvConfirmed: boolean },
): Promise<SingleOutcome> {
  const started = Date.now();
  await new Promise<void>((resolve, reject) => {
    if (opts.signal?.aborted) return reject(opts.signal.reason);
    const timer = setTimeout(resolve, MOCK_DELAY_MS);
    opts.signal?.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(opts.signal?.reason);
    });
  });
  const data = mockSingleMatch(cvId, input, { cvConfirmed: opts.cvConfirmed });
  return { ok: true, data, source: "mock", elapsedMs: Date.now() - started };
}
