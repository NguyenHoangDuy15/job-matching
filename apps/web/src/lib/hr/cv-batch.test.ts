import { test } from "node:test";
import assert from "node:assert/strict";
import {
  hrBatchErrorMessage,
  hrCvStoragePath,
  prepareBatchFiles,
  runWithConcurrency,
} from "./cv-batch.ts";

const te = new TextEncoder();

function pdfFile(name: string, body = "1"): File {
  return new File([te.encode(`%PDF-1.7\n%${body}\n`)], name, { type: "application/pdf" });
}

test("hrCvStoragePath: tạo đúng định dạng o/{orgId}/{jobId}/{cvId}.{ext}", () => {
  assert.equal(
    hrCvStoragePath("10000000-0000-0000-0000-00000000000a", 12, "c1000000-0000-0000-0000-000000000001", "pdf"),
    "o/10000000-0000-0000-0000-00000000000a/12/c1000000-0000-0000-0000-000000000001.pdf",
  );
});

test("prepareBatchFiles: nhận 20 file hợp lệ, phát hiện trùng SHA-256 trong cùng lô và file sai loại", async () => {
  const files = [
    ...Array.from({ length: 18 }, (_, i) => pdfFile(`cv_${i + 1}.pdf`, `content_${i + 1}`)),
    pdfFile("cv_1_copy.pdf", "content_1"), // trùng với cv_1.pdf
    new File([te.encode("not a pdf")], "fake.pdf"), // sai magic bytes
  ];
  const res = await prepareBatchFiles(files);
  assert.equal(res.ok, true);
  if (res.ok) {
    assert.equal(res.fromZip, false);
    assert.equal(res.items.length, 20);
    assert.equal(res.items.filter((x) => x.status === "ready").length, 18);
    assert.equal(res.items.filter((x) => x.status === "duplicate").length, 1);
    assert.equal(res.items.filter((x) => x.status === "invalid").length, 1);
  }
});

test("prepareBatchFiles: chặn quá 50 file lẻ và chặn trộn ZIP với file khác", async () => {
  const fiftyOne = Array.from({ length: 51 }, (_, i) => pdfFile(`cv_${i + 1}.pdf`, String(i)));
  const r1 = await prepareBatchFiles(fiftyOne);
  assert.equal(r1.ok, false);
  if (!r1.ok) assert.match(r1.error, /50/);

  const mixed = [pdfFile("cv1.pdf"), new File([new Uint8Array([0x50, 0x4b, 0x03, 0x04])], "batch.zip")];
  const r2 = await prepareBatchFiles(mixed);
  assert.equal(r2.ok, false);
  if (!r2.ok) assert.match(r2.error, /Không trộn file ZIP/i);
});

test("runWithConcurrency: không vượt quá giới hạn song song", async () => {
  let active = 0;
  let peak = 0;
  const done: number[] = [];
  await runWithConcurrency([1, 2, 3, 4, 5, 6, 7], 3, async (n) => {
    active += 1;
    peak = Math.max(peak, active);
    await new Promise((r) => setTimeout(r, 10));
    done.push(n);
    active -= 1;
  });
  assert.ok(peak <= 3);
  assert.equal(done.length, 7);
});

test("hrBatchErrorMessage: dịch đủ các mã lỗi migration 0033", () => {
  assert.match(hrBatchErrorMessage({ code: "42501" }), /không có quyền/i);
  assert.match(hrBatchErrorMessage({ code: "P0002" }), /Không tìm thấy JD/i);
  assert.match(hrBatchErrorMessage({ code: "23505" }), /đã tồn tại/i);
  assert.match(hrBatchErrorMessage({ code: "23514" }), /đồng ý/i);
  assert.match(hrBatchErrorMessage({ code: "53400" }), /50 CV/);
  assert.match(hrBatchErrorMessage({ code: "55000" }), /Storage/);
  assert.match(hrBatchErrorMessage({ code: "PGRST202" }), /0033/);
});
