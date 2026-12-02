import { test } from "node:test";
import assert from "node:assert/strict";
import {
  filterAndSliceCandidates,
  formatScoreComponent,
  formatScoreH,
  triggerHrRank,
  type RankedCandidateRow,
} from "./hr-rank.ts";

function cand(rank: number, over: Partial<RankedCandidateRow> = {}): RankedCandidateRow {
  return {
    request_id: 1,
    ranked_at: "2026-12-09T01:00:00Z",
    engine_version: "hr-rank-v1+v1",
    ranked_total: 25,
    job_id: 3,
    cv_id: `cv-${rank}`,
    rank,
    display_name: `Ứng viên ${rank}`,
    target_title: "Backend Developer",
    years_exp: rank % 2 === 0 ? 4 : 1.5,
    score_h: 95 - rank,
    k: 0.8,
    m: 0.9,
    e: null,
    x: 1,
    gap: { strong: [{ skill_id: "python", name: "Python", level: "required" }], weak: [], missing: [] },
    explanation: "Khớp 2/2 kỹ năng bắt buộc",
    review_status: "new",
    review_note: null,
    review_updated_at: null,
    cv_skill_slugs: rank <= 10 ? ["python", "sql"] : ["python"],
    ...over,
  };
}

test("filterAndSliceCandidates: đổi N = 5, 10, 20 chỉ cắt trên tập đã lưu, giữ thứ tự ổn định", () => {
  const all = Array.from({ length: 25 }, (_, i) => cand(i + 1));
  const empty = { minYears: null, requiredSkills: [] };
  assert.equal(filterAndSliceCandidates(all, empty, 5).visible.length, 5);
  assert.equal(filterAndSliceCandidates(all, empty, 10).visible.length, 10);
  assert.equal(filterAndSliceCandidates(all, empty, 20).visible.length, 20);
  assert.equal(filterAndSliceCandidates(all, empty, "all").visible.length, 25);
  assert.deepEqual(
    filterAndSliceCandidates(all, empty, 5).visible.map((c) => c.rank),
    [1, 2, 3, 4, 5],
  );
});

test("filterAndSliceCandidates: lọc số năm kinh nghiệm và kỹ năng bắt buộc", () => {
  const all = Array.from({ length: 12 }, (_, i) => cand(i + 1));
  // rank chẵn có years_exp = 4; rank <= 10 có cả python + sql → rank 2, 4, 6, 8, 10
  const out = filterAndSliceCandidates(all, { minYears: 3, requiredSkills: ["python", "sql"] }, 20);
  assert.deepEqual(
    out.visible.map((c) => c.rank),
    [2, 4, 6, 8, 10],
  );
  // Bộ lọc không có ai đạt → rỗng
  const none = filterAndSliceCandidates(all, { minYears: 10, requiredSkills: ["rust"] }, 5);
  assert.equal(none.visible.length, 0);

  // Lọc theo trạng thái review (S6-T06)
  const withReview = [
    cand(1, { review_status: "shortlist" }),
    cand(2, { review_status: "rejected" }),
    cand(3, { review_status: "shortlist" }),
    cand(4, { review_status: "new" }),
  ];
  const shortlisted = filterAndSliceCandidates(
    withReview,
    { minYears: null, requiredSkills: [], reviewStatus: "shortlist" },
    "all",
  );
  assert.deepEqual(
    shortlisted.visible.map((c) => c.rank),
    [1, 3],
  );
});

test("formatScoreComponent và formatScoreH: thành phần null hiển thị dấu gạch ngang —", () => {
  assert.equal(formatScoreComponent(null), "—");
  assert.equal(formatScoreComponent(0.846), "85");
  assert.equal(formatScoreComponent(0), "0");
  assert.equal(formatScoreH("84.5"), "84,5");
  assert.equal(formatScoreH(null), "—");
});

test("triggerHrRank: gửi POST /match/hr-rank kèm Bearer, 401 refresh một lần", async () => {
  const authHeaders: string[] = [];
  const fetchImpl = (async (_url: string, init: RequestInit) => {
    authHeaders.push((init.headers as Record<string, string>).Authorization);
    if (authHeaders.length === 1) return new Response("{}", { status: 401 });
    return new Response(JSON.stringify({ request_id: 99, ranked_count: 19, latency_ms: 120 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;

  const res = await triggerHrRank(3, {
    apiUrl: "https://api.test",
    auth: { token: async () => "t1", refresh: async () => "t2" },
    fetchImpl,
  });
  assert.equal(res.ok, true);
  if (res.ok) {
    assert.equal(res.requestId, 99);
    assert.equal(res.rankedCount, 19);
  }
  assert.deepEqual(authHeaders, ["Bearer t1", "Bearer t2"]);
});
