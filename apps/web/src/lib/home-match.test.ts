// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { homeMatchState, type HomeCvRow } from "./home-match.ts";

const cv = (id: string, parse_status: string, extra: Partial<HomeCvRow> = {}): HomeCvRow => ({
  id,
  mime: "application/pdf",
  original_name: `${id}.pdf`,
  parse_status,
  is_primary: false,
  created_at: "2026-11-20T00:00:00Z",
  ...extra,
});

test("thẻ Việc phù hợp: chưa có CV, đang đọc, lỗi, sẵn sàng (CV chính trước, rồi mới nhất)", () => {
  assert.deepEqual(homeMatchState([]), { kind: "none" });
  assert.deepEqual(homeMatchState([cv("a", "parsing"), cv("b", "failed")]), { kind: "reading" });
  assert.deepEqual(homeMatchState([cv("a", "failed")]), { kind: "failed" });

  assert.deepEqual(homeMatchState([cv("moi", "parsed", { created_at: "2026-11-25T00:00:00Z" }), cv("chinh", "parsed", { is_primary: true }), cv("c", "queued")]), {
    kind: "ready",
    cvLabel: "chinh.pdf",
    isPrimary: true,
    readyCount: 2,
  });
  assert.deepEqual(homeMatchState([cv("cu", "parsed"), cv("moi", "parsed", { created_at: "2026-11-25T00:00:00Z", original_name: null })]), {
    kind: "ready",
    cvLabel: "CV PDF",
    isPrimary: false,
    readyCount: 2,
  });
});
