import { test } from "node:test";
import assert from "node:assert/strict";
import {
  mapParseErrorVi,
  mergeRealtimeCvUpdate,
  retryBatchCvErrorMessage,
  rowsToBatchSnapshot,
  summarizeBatch,
  type BatchFileItem,
  type BatchProgressRow,
} from "./batch-progress.ts";

function item(id: string, status: BatchFileItem["status"], parseError: string | null = null): BatchFileItem {
  return { cvId: id, displayName: `${id}.pdf`, sizeBytes: 1024, status, parseError, createdAt: "2026-12-08T01:00:00Z" };
}

test("summarizeBatch: tổng trạng thái khớp, file lỗi vẫn đạt 100% khi tất cả đã terminal", () => {
  const items = [
    ...Array.from({ length: 19 }, (_, i) => item(`cv-${i + 1}`, "parsed")),
    item("cv-20", "failed", "corrupt_file"),
  ];
  const s = summarizeBatch(items, 20);
  assert.equal(s.total, 20);
  assert.equal(s.processed, 20);
  assert.equal(s.inProgress, 0);
  assert.equal(s.parsed, 19);
  assert.equal(s.failed, 1);
  assert.equal(s.queued + s.parsing + s.parsed + s.failed, s.total);
  assert.equal(s.progressPct, 100);
  assert.equal(s.isTerminal, true);
  assert.equal(s.derivedStatus, "completed_with_errors");
});

test("summarizeBatch: tất cả parsed → completed; còn queued/parsing → processing (< 100%)", () => {
  const allOk = summarizeBatch([item("1", "parsed"), item("2", "parsed")], 2);
  assert.equal(allOk.derivedStatus, "completed");
  assert.equal(allOk.progressPct, 100);

  const running = summarizeBatch([item("1", "parsed"), item("2", "parsing"), item("3", "queued")], 3);
  assert.equal(running.derivedStatus, "processing");
  assert.equal(running.processed, 1);
  assert.equal(running.inProgress, 2);
  assert.equal(running.progressPct, 33);
  assert.equal(running.isTerminal, false);
});

test("mergeRealtimeCvUpdate: cập nhật theo cvId, không tạo dòng trùng và giữ tên hiển thị cũ", () => {
  const initial = [item("a", "queued"), item("b", "queued")];
  const step1 = mergeRealtimeCvUpdate(initial, { cvId: "a", status: "parsing" });
  const step2 = mergeRealtimeCvUpdate(step1, { cvId: "a", status: "parsed", parseError: null });
  const step3 = mergeRealtimeCvUpdate(step2, { cvId: "a", status: "parsed", parseError: null });
  assert.equal(step3.length, 2);
  assert.equal(step3[0].status, "parsed");
  assert.equal(step3[0].displayName, "a.pdf");

  const added = mergeRealtimeCvUpdate(step3, { cvId: "c", status: "failed", parseError: "ocr_required", displayName: "scan.pdf" });
  assert.equal(added.length, 3);
  assert.equal(added[2].displayName, "scan.pdf");
});

test("mapParseErrorVi: ánh xạ cố định, không render nguyên văn exception từ worker", () => {
  const ocr = mapParseErrorVi("ocr_required");
  assert.match(ocr.message, /scan/i);
  assert.equal(ocr.retryable, false);

  const exhausted = mapParseErrorVi("retry_exhausted");
  assert.equal(exhausted.retryable, true);

  const rawException = mapParseErrorVi("Traceback (most recent call last): KeyError('secret_token')");
  assert.ok(!rawException.message.includes("Traceback"));
  assert.ok(!rawException.message.includes("secret_token"));
});

test("rowsToBatchSnapshot: gom dòng view, bỏ trùng cv_id và xử lý lô chưa có CV", () => {
  const rows: BatchProgressRow[] = [
    {
      batch_id: "b1",
      job_id: 3,
      batch_file_count: 2,
      batch_status: "processing",
      batch_created_at: "2026-12-08T01:00:00Z",
      batch_completed_at: null,
      cv_id: "c1",
      display_name: "cv1.pdf",
      size_bytes: 2048,
      parse_status: "parsed",
      parse_error: null,
      created_at: "2026-12-08T01:00:01Z",
      parse_started_at: null,
    },
    {
      batch_id: "b1",
      job_id: 3,
      batch_file_count: 2,
      batch_status: "processing",
      batch_created_at: "2026-12-08T01:00:00Z",
      batch_completed_at: null,
      cv_id: "c1",
      display_name: "cv1.pdf",
      size_bytes: 2048,
      parse_status: "parsed",
      parse_error: null,
      created_at: "2026-12-08T01:00:01Z",
      parse_started_at: null,
    },
  ];
  const snap = rowsToBatchSnapshot(rows);
  assert.ok(snap);
  assert.equal(snap.meta.jobId, 3);
  assert.equal(snap.items.length, 1);
  assert.equal(retryBatchCvErrorMessage({ code: "P0002" }).includes("Không tìm thấy"), true);
});
