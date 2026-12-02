// Helper thuần cho đánh giá ứng viên (Mới / Shortlist / Loại), ghi chú và xuất shortlist CSV/XLSX (S6-T06, US-26).
// - Không phụ thuộc thư viện ngoài: xuất CSV UTF-8 BOM + OOXML .xlsx hợp lệ (dùng crc32 từ zip-reader.ts).
// - Chống CSV/Excel formula injection cho các ô bắt đầu bằng =, +, -, @, \t, \r (kể cả sau khoảng trắng đầu).
import { formatScoreComponent, toNumeric, type RankedCandidateRow, type ReviewStatus } from "./hr-rank.ts";
import { crc32 } from "./zip-reader.ts";

export const MAX_REVIEW_NOTE = 1000;
export const REVIEW_STATUSES: readonly ReviewStatus[] = ["new", "shortlist", "rejected"];

export function isReviewStatus(value: unknown): value is ReviewStatus {
  return value === "new" || value === "shortlist" || value === "rejected";
}

/** Chuẩn hóa ghi chú dạng văn bản thuần: bỏ ký tự điều khiển NUL/C0, trim, giới hạn ≤ 1000 ký tự. */
export function sanitizeReviewNote(
  raw: string | null | undefined,
): { ok: true; value: string | null } | { ok: false; error: string } {
  const normalized = (raw ?? "")
    .replace(/\r\n?/g, "\n")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .trim();
  if (!normalized) return { ok: true, value: null };
  if (normalized.length > MAX_REVIEW_NOTE) {
    return { ok: false, error: `Ghi chú quá dài (tối đa ${MAX_REVIEW_NOTE} ký tự).` };
  }
  return { ok: true, value: normalized };
}

export function hrReviewErrorMessage(
  err: { code?: string | null; message?: string | null } | null | undefined,
): string {
  switch (err?.code) {
    case "42501":
      return "Bạn không có quyền đánh giá ứng viên này.";
    case "22023":
      return `Trạng thái đánh giá hoặc ghi chú không hợp lệ (tối đa ${MAX_REVIEW_NOTE} ký tự).`;
    case "P0002":
      return "Không tìm thấy ứng viên thuộc tin tuyển dụng này.";
    case "PGRST202":
      return "Database chưa có migration 0038 (api.hr_review_candidate). Báo nhóm chạy migration rồi thử lại.";
    default:
      return "Chưa lưu được đánh giá ứng viên, hãy thử lại.";
  }
}

export type ShortlistExportRow = Pick<
  RankedCandidateRow,
  | "cv_id"
  | "rank"
  | "display_name"
  | "target_title"
  | "score_h"
  | "k"
  | "m"
  | "e"
  | "x"
  | "years_exp"
  | "explanation"
  | "review_status"
  | "review_note"
>;

/** Chỉ lấy các ứng viên đang ở trạng thái Shortlist và giữ đúng thứ tự hạng tăng dần. */
export function selectShortlistRows<T extends Pick<RankedCandidateRow, "rank" | "review_status">>(
  candidates: readonly T[],
): T[] {
  return candidates
    .filter((c) => c.review_status === "shortlist")
    .slice()
    .sort((a, b) => a.rank - b.rank);
}

/** Tên file xuất không chứa dữ liệu nhạy cảm: shortlist-{job_id}-{yyyyMMdd}.{ext} (múi giờ Việt Nam). */
export function shortlistFilename(jobId: number, ext: "csv" | "xlsx", now: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(now);
  const y = parts.find((p) => p.type === "year")?.value ?? "0000";
  const m = parts.find((p) => p.type === "month")?.value ?? "01";
  const d = parts.find((p) => p.type === "day")?.value ?? "01";
  return `shortlist-${jobId}-${y}${m}${d}.${ext}`;
}

const FORMULA_START_RE = /^[=+\-@\t\r]/;
const FORMULA_AFTER_SPACE_RE = /^[ \t]+[=+\-@]/;

/**
 * Vô hiệu hóa CSV/Excel formula injection cho giá trị chuỗi bắt đầu bằng =, +, -, @, \t, \r
 * (kể cả khi có khoảng trắng đầu dòng). Giá trị số thuần (VD: điểm, hạng) không gọi hàm này.
 */
export function neutralizeFormula(value: string): string {
  if (!value) return "";
  const cleaned = value.replace(/\r\n?/g, "\n").replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "");
  if (FORMULA_START_RE.test(cleaned) || FORMULA_AFTER_SPACE_RE.test(cleaned)) {
    return `'${cleaned}`;
  }
  return cleaned;
}

export const SHORTLIST_HEADERS = [
  "Hạng",
  "Ứng viên",
  "Chức danh CV",
  "Điểm H",
  "K (Từ khóa)",
  "M (Kỹ năng)",
  "E (Ngữ nghĩa)",
  "X (Kinh nghiệm)",
  "Năm kinh nghiệm",
  "Tóm tắt",
  "Ghi chú HR",
] as const;

type CellValue = { kind: "number"; value: number } | { kind: "text"; value: string };

function scoreComponentCell(v: number | null | undefined): CellValue {
  if (v === null || v === undefined || !Number.isFinite(v)) {
    return { kind: "text", value: "—" };
  }
  return { kind: "number", value: Math.round(Math.max(0, Math.min(1, v)) * 100) };
}

function rowToCells(c: ShortlistExportRow): CellValue[] {
  const scoreH = toNumeric(c.score_h);
  const years = toNumeric(c.years_exp);
  return [
    { kind: "number", value: c.rank },
    { kind: "text", value: neutralizeFormula(c.display_name || "") },
    { kind: "text", value: neutralizeFormula(c.target_title ?? "") },
    scoreH !== null ? { kind: "number", value: Math.round(scoreH * 10) / 10 } : { kind: "text", value: "—" },
    scoreComponentCell(c.k),
    scoreComponentCell(c.m),
    scoreComponentCell(c.e),
    scoreComponentCell(c.x),
    years !== null ? { kind: "number", value: years } : { kind: "text", value: "—" },
    { kind: "text", value: neutralizeFormula(c.explanation ?? "") },
    { kind: "text", value: neutralizeFormula(c.review_note ?? "") },
  ];
}

function csvEscape(raw: string): string {
  if (/[",\r\n]/.test(raw)) {
    return `"${raw.replace(/"/g, '""')}"`;
  }
  return raw;
}

/** Xuất CSV UTF-8 có BOM (\uFEFF) để Excel mở tiếng Việt chuẩn; chỉ gồm các ứng viên shortlist. */
export function buildShortlistCsv(candidates: readonly ShortlistExportRow[]): string {
  const rows = selectShortlistRows(candidates);
  const lines: string[] = [SHORTLIST_HEADERS.map(csvEscape).join(",")];
  for (const c of rows) {
    const scoreH = toNumeric(c.score_h);
    const years = toNumeric(c.years_exp);
    const cols = [
      String(c.rank),
      neutralizeFormula(c.display_name || ""),
      neutralizeFormula(c.target_title ?? ""),
      scoreH !== null ? scoreH.toFixed(1) : "—",
      formatScoreComponent(c.k),
      formatScoreComponent(c.m),
      formatScoreComponent(c.e),
      formatScoreComponent(c.x),
      years !== null ? String(years) : "—",
      neutralizeFormula(c.explanation ?? ""),
      neutralizeFormula(c.review_note ?? ""),
    ];
    lines.push(cols.map(csvEscape).join(","));
  }
  return `\uFEFF${lines.join("\r\n")}\r\n`;
}

// =====================================================================================
// OOXML (.xlsx) generator không phụ thuộc thư viện ngoài (ZIP STORE + SpreadsheetML).
// =====================================================================================

function xmlEscape(text: string): string {
  return text
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function colLetter(index0: number): string {
  let n = index0 + 1;
  let out = "";
  while (n > 0) {
    const rem = (n - 1) % 26;
    out = String.fromCharCode(65 + rem) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

function buildWorksheetXml(rows: readonly ShortlistExportRow[]): string {
  const colWidths = [8, 28, 24, 11, 13, 13, 14, 16, 16, 36, 42];
  const colsXml = colWidths
    .map((w, idx) => `<col min="${idx + 1}" max="${idx + 1}" width="${w}" customWidth="1"/>`)
    .join("");

  const headerCells = SHORTLIST_HEADERS.map((h, colIdx) => {
    const ref = `${colLetter(colIdx)}1`;
    return `<c r="${ref}" s="1" t="inlineStr"><is><t>${xmlEscape(h)}</t></is></c>`;
  }).join("");

  const dataRowsXml = rows
    .map((row, rowIdx) => {
      const excelRow = rowIdx + 2;
      const cells = rowToCells(row)
        .map((cell, colIdx) => {
          const ref = `${colLetter(colIdx)}${excelRow}`;
          if (cell.kind === "number") {
            return `<c r="${ref}" t="n"><v>${cell.value}</v></c>`;
          }
          if (!cell.value) {
            return `<c r="${ref}" t="inlineStr"><is><t/></is></c>`;
          }
          return `<c r="${ref}" t="inlineStr"><is><t xml:space="preserve">${xmlEscape(cell.value)}</t></is></c>`;
        })
        .join("");
      return `<row r="${excelRow}">${cells}</row>`;
    })
    .join("");

  return (
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">` +
    `<cols>${colsXml}</cols>` +
    `<sheetData><row r="1">${headerCells}</row>${dataRowsXml}</sheetData>` +
    `</worksheet>`
  );
}

const CONTENT_TYPES_XML =
  `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
  `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">` +
  `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>` +
  `<Default Extension="xml" ContentType="application/xml"/>` +
  `<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>` +
  `<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>` +
  `<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>` +
  `</Types>`;

const ROOT_RELS_XML =
  `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
  `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
  `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>` +
  `</Relationships>`;

const WORKBOOK_XML =
  `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
  `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ` +
  `xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">` +
  `<sheets><sheet name="Shortlist" sheetId="1" r:id="rId1"/></sheets>` +
  `</workbook>`;

const WORKBOOK_RELS_XML =
  `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
  `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
  `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>` +
  `<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>` +
  `</Relationships>`;

const STYLES_XML =
  `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
  `<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">` +
  `<fonts count="2">` +
  `<font><sz val="11"/><name val="Calibri"/></font>` +
  `<font><b/><sz val="11"/><name val="Calibri"/></font>` +
  `</fonts>` +
  `<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>` +
  `<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>` +
  `<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>` +
  `<cellXfs count="2">` +
  `<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>` +
  `<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>` +
  `</cellXfs>` +
  `</styleSheet>`;

function buildZipStore(entries: readonly { path: string; data: Uint8Array }[]): Uint8Array {
  const enc = new TextEncoder();
  const localParts: Uint8Array[] = [];
  const centralParts: Uint8Array[] = [];
  let offset = 0;

  for (const entry of entries) {
    const nameBytes = enc.encode(entry.path);
    const crc = crc32(entry.data);
    const size = entry.data.byteLength;

    const lfh = new Uint8Array(30 + nameBytes.length);
    const lv = new DataView(lfh.buffer);
    lv.setUint32(0, 0x04034b50, true); // Local file header signature
    lv.setUint16(4, 20, true); // Version needed (2.0)
    lv.setUint16(6, 0x0800, true); // UTF-8 filename flag
    lv.setUint16(8, 0, true); // Compression method: STORE
    lv.setUint16(10, 0, true); // Mod time
    lv.setUint16(12, 0x0021, true); // Mod date (1980-01-01)
    lv.setUint32(14, crc, true);
    lv.setUint32(18, size, true);
    lv.setUint32(22, size, true);
    lv.setUint16(26, nameBytes.length, true);
    lv.setUint16(28, 0, true);
    lfh.set(nameBytes, 30);

    const cdfh = new Uint8Array(46 + nameBytes.length);
    const cv = new DataView(cdfh.buffer);
    cv.setUint32(0, 0x02014b50, true); // Central directory signature
    cv.setUint16(4, 20, true); // Version made by
    cv.setUint16(6, 20, true); // Version needed
    cv.setUint16(8, 0x0800, true); // UTF-8 flag
    cv.setUint16(10, 0, true); // Method: STORE
    cv.setUint16(12, 0, true);
    cv.setUint16(14, 0x0021, true);
    cv.setUint32(16, crc, true);
    cv.setUint32(20, size, true);
    cv.setUint32(24, size, true);
    cv.setUint16(28, nameBytes.length, true);
    cv.setUint16(30, 0, true);
    cv.setUint16(32, 0, true);
    cv.setUint16(34, 0, true);
    cv.setUint16(36, 0, true);
    cv.setUint32(38, 0, true);
    cv.setUint32(42, offset, true);
    cdfh.set(nameBytes, 46);

    localParts.push(lfh, entry.data);
    centralParts.push(cdfh);
    offset += lfh.byteLength + size;
  }

  const cdStart = offset;
  let cdSize = 0;
  for (const c of centralParts) cdSize += c.byteLength;

  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(4, 0, true);
  ev.setUint16(6, 0, true);
  ev.setUint16(8, entries.length, true);
  ev.setUint16(10, entries.length, true);
  ev.setUint32(12, cdSize, true);
  ev.setUint32(16, cdStart, true);
  ev.setUint16(20, 0, true);

  const total = cdStart + cdSize + eocd.byteLength;
  const out = new Uint8Array(total);
  let pos = 0;
  for (const part of localParts) {
    out.set(part, pos);
    pos += part.byteLength;
  }
  for (const part of centralParts) {
    out.set(part, pos);
    pos += part.byteLength;
  }
  out.set(eocd, pos);
  return out;
}

/** Xuất file .xlsx hợp lệ (OOXML) chỉ chứa các ứng viên shortlist theo đúng thứ tự xếp hạng. */
export function buildShortlistXlsx(candidates: readonly ShortlistExportRow[]): Uint8Array {
  const rows = selectShortlistRows(candidates);
  const enc = new TextEncoder();
  return buildZipStore([
    { path: "[Content_Types].xml", data: enc.encode(CONTENT_TYPES_XML) },
    { path: "_rels/.rels", data: enc.encode(ROOT_RELS_XML) },
    { path: "xl/workbook.xml", data: enc.encode(WORKBOOK_XML) },
    { path: "xl/_rels/workbook.xml.rels", data: enc.encode(WORKBOOK_RELS_XML) },
    { path: "xl/styles.xml", data: enc.encode(STYLES_XML) },
    { path: "xl/worksheets/sheet1.xml", data: enc.encode(buildWorksheetXml(rows)) },
  ]);
}
