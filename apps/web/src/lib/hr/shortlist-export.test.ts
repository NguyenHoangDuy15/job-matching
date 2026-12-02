import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MAX_REVIEW_NOTE,
  buildShortlistCsv,
  buildShortlistXlsx,
  hrReviewErrorMessage,
  isReviewStatus,
  neutralizeFormula,
  sanitizeReviewNote,
  selectShortlistRows,
  shortlistFilename,
  type ShortlistExportRow,
} from "./shortlist-export.ts";
import { extractCvZip } from "./zip-reader.ts";

function row(rank: number, over: Partial<ShortlistExportRow> = {}): ShortlistExportRow {
  return {
    cv_id: `cv-${rank}`,
    rank,
    display_name: `Nguyễn Văn ${rank}`,
    target_title: "Backend Developer",
    score_h: 92.4 - rank,
    k: 0.85,
    m: 0.9,
    e: 0.72,
    x: 1,
    years_exp: 3.5,
    explanation: "Khớp 3/3 kỹ năng bắt buộc",
    review_status: "shortlist",
    review_note: "Phù hợp phỏng vấn vòng 1",
    ...over,
  };
}

test("sanitizeReviewNote và isReviewStatus: trim, bỏ control char, chặn quá 1000 ký tự", () => {
  assert.equal(isReviewStatus("new"), true);
  assert.equal(isReviewStatus("shortlist"), true);
  assert.equal(isReviewStatus("rejected"), true);
  assert.equal(isReviewStatus("approved"), false);

  assert.deepEqual(sanitizeReviewNote("   "), { ok: true, value: null });
  assert.deepEqual(sanitizeReviewNote("  Gọi phỏng vấn\r\nThứ 2\u0000 "), {
    ok: true,
    value: "Gọi phỏng vấn\nThứ 2",
  });
  const tooLong = sanitizeReviewNote("a".repeat(MAX_REVIEW_NOTE + 1));
  assert.equal(tooLong.ok, false);
});

test("hrReviewErrorMessage: map đúng mã lỗi DB", () => {
  assert.match(hrReviewErrorMessage({ code: "42501" }), /quyền/);
  assert.match(hrReviewErrorMessage({ code: "22023" }), /1000/);
  assert.match(hrReviewErrorMessage({ code: "P0002" }), /Không tìm thấy/);
  assert.match(hrReviewErrorMessage({ code: "PGRST202" }), /0038/);
});

test("selectShortlistRows: chỉ lấy shortlist, bỏ new/rejected và sắp tăng dần theo rank", () => {
  const input = [
    row(5, { review_status: "shortlist" }),
    row(1, { review_status: "rejected" }),
    row(2, { review_status: "shortlist" }),
    row(3, { review_status: "new" }),
  ];
  const out = selectShortlistRows(input);
  assert.deepEqual(
    out.map((r) => r.rank),
    [2, 5],
  );
});

test("neutralizeFormula: vô hiệu hóa công thức bắt đầu bằng =, +, -, @, tab hoặc sau khoảng trắng", () => {
  assert.equal(neutralizeFormula("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0");
  assert.equal(neutralizeFormula("+1+1"), "'+1+1");
  assert.equal(neutralizeFormula("-2+3"), "'-2+3");
  assert.equal(neutralizeFormula("@SUM(A1:A2)"), "'@SUM(A1:A2)");
  assert.equal(neutralizeFormula("  =HYPERLINK(\"http://evil\")"), "'  =HYPERLINK(\"http://evil\")");
  assert.equal(neutralizeFormula("\t=1+2"), "'\t=1+2");
  assert.equal(neutralizeFormula("Nguyễn Văn An — Senior"), "Nguyễn Văn An — Senior");
  assert.equal(neutralizeFormula(""), "");
});

test("shortlistFilename: dùng định dạng shortlist-{job_id}-{yyyyMMdd}.{ext}, không có dữ liệu nhạy cảm", () => {
  // 2026-12-09T18:00:00Z = 2026-12-10 01:00:00 giờ Việt Nam (UTC+7)
  const d = new Date("2026-12-09T18:00:00Z");
  assert.equal(shortlistFilename(42, "xlsx", d), "shortlist-42-20261210.xlsx");
  assert.equal(shortlistFilename(42, "csv", d), "shortlist-42-20261210.csv");
});

test("buildShortlistCsv: UTF-8 BOM, giữ tiếng Việt, lọc shortlist và chống formula injection", () => {
  const csv = buildShortlistCsv([
    row(3, {
      display_name: "=HYPERLINK(\"http://x\",\"Ứng viên 3\")",
      review_note: "+Ghi chú, có dấu phẩy và \"ngoặc kép\"",
      e: null,
    }),
    row(1, { display_name: "Trần Thị Loại", review_status: "rejected" }),
    row(2, { display_name: "Phạm Minh Anh", review_note: "Rất tốt" }),
  ]);

  assert.equal(csv.startsWith("\uFEFF"), true);
  assert.equal(csv.includes("Trần Thị Loại"), false);
  const lines = csv.slice(1).trimEnd().split("\r\n");
  assert.equal(lines.length, 3); // header + 2 shortlist rows
  assert.match(lines[0], /^Hạng,Ứng viên,Chức danh CV,Điểm H,/);
  // Rank 2 phải đứng trước rank 3
  assert.match(lines[1], /^2,Phạm Minh Anh,/);
  // Rank 3: công thức bị thêm nháy đơn và trích dẫn RFC-4180
  assert.match(lines[2], /^3,"'=HYPERLINK\(""http:\/\/x"",""Ứng viên 3""\)"/);
  assert.equal(lines[2].includes(",—,"), true);
  assert.equal(lines[2].includes("\"'+" + "Ghi chú, có dấu phẩy và \"\"ngoặc kép\"\"\""), true);
});

test("buildShortlistXlsx: tạo OOXML .xlsx hợp lệ, giải nén đủ 6 file, chống công thức & escape XML", async () => {
  const bytes = buildShortlistXlsx([
    row(2, {
      display_name: "=1+1 <script>alert(1)</script>",
      review_note: "@SUM(A1) & note",
      review_status: "shortlist",
    }),
    row(1, { display_name: "Bị loại", review_status: "rejected" }),
  ]);

  // Chữ ký PK\x03\x04 của file ZIP/XLSX
  assert.equal(bytes[0], 0x50);
  assert.equal(bytes[1], 0x4b);

  const ab = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const unpacked = await extractCvZip(ab);
  assert.equal(unpacked.ok, true);
  if (!unpacked.ok) return;

  const paths = unpacked.files.map((f) => f.entryPath).sort();
  assert.deepEqual(paths, [
    "[Content_Types].xml",
    "_rels/.rels",
    "xl/_rels/workbook.xml.rels",
    "xl/styles.xml",
    "xl/workbook.xml",
    "xl/worksheets/sheet1.xml",
  ]);

  const sheetEntry = unpacked.files.find((f) => f.entryPath === "xl/worksheets/sheet1.xml");
  assert.ok(sheetEntry);
  const xml = new TextDecoder().decode(sheetEntry.bytes);
  assert.equal(xml.includes("Bị loại"), false);
  assert.equal(xml.includes("&apos;=1+1 &lt;script&gt;alert(1)&lt;/script&gt;"), true);
  assert.equal(xml.includes("&apos;@SUM(A1) &amp; note"), true);
  assert.equal(xml.includes("<c r=\"A2\" t=\"n\"><v>2</v></c>"), true);
});
