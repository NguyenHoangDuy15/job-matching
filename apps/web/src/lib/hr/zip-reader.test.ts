import { test } from "node:test";
import assert from "node:assert/strict";
import { crc32, extractCvZip, isIgnoredZipEntry, isUnsafeZipPath } from "./zip-reader.ts";

const te = new TextEncoder();

type ZipEntrySpec = {
  name: string;
  data?: Uint8Array;
  method?: 0 | 8;
  flags?: number;
  extAttr?: number;
  overrideUncompSize?: number;
  overrideCrc?: number;
};

async function deflateRaw(data: Uint8Array): Promise<Uint8Array> {
  const copy = new Uint8Array(data.byteLength);
  copy.set(data);
  const stream = new Blob([copy]).stream().pipeThrough(new CompressionStream("deflate-raw"));
  const ab = await new Response(stream).arrayBuffer();
  return new Uint8Array(ab);
}

/** Dựng một file ZIP chuẩn (STORE hoặc DEFLATE) trong bộ nhớ để test các kịch bản bảo mật. */
async function buildZip(entries: ZipEntrySpec[]): Promise<ArrayBuffer> {
  const localParts: Uint8Array[] = [];
  const cdParts: Uint8Array[] = [];
  let offset = 0;

  for (const e of entries) {
    const nameBytes = te.encode(e.name);
    const raw = e.data ?? new Uint8Array();
    const method = e.method ?? 0;
    const comp = method === 8 ? await deflateRaw(raw) : raw;
    const crc = e.overrideCrc ?? crc32(raw);
    const uncompSize = e.overrideUncompSize ?? raw.byteLength;
    const flags = e.flags ?? 0;
    const extAttr = e.extAttr ?? 0;

    const lfh = new Uint8Array(30 + nameBytes.length);
    const lv = new DataView(lfh.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(6, flags, true);
    lv.setUint16(8, method, true);
    lv.setUint32(14, crc, true);
    lv.setUint32(18, comp.byteLength, true);
    lv.setUint32(22, uncompSize, true);
    lv.setUint16(26, nameBytes.length, true);
    lfh.set(nameBytes, 30);

    const cdfh = new Uint8Array(46 + nameBytes.length);
    const cv = new DataView(cdfh.buffer);
    cv.setUint32(0, 0x02014b50, true);
    cv.setUint16(4, 0x0314, true); // Unix
    cv.setUint16(6, 20, true);
    cv.setUint16(8, flags, true);
    cv.setUint16(10, method, true);
    cv.setUint32(16, crc, true);
    cv.setUint32(20, comp.byteLength, true);
    cv.setUint32(24, uncompSize, true);
    cv.setUint16(28, nameBytes.length, true);
    cv.setUint32(38, extAttr, true);
    cv.setUint32(42, offset, true);
    cdfh.set(nameBytes, 46);

    localParts.push(lfh, comp);
    cdParts.push(cdfh);
    offset += lfh.byteLength + comp.byteLength;
  }

  const cdSize = cdParts.reduce((s, p) => s + p.byteLength, 0);
  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(8, entries.length, true);
  ev.setUint16(10, entries.length, true);
  ev.setUint32(12, cdSize, true);
  ev.setUint32(16, offset, true);

  const total = offset + cdSize + eocd.byteLength;
  const out = new Uint8Array(total);
  let p = 0;
  for (const part of [...localParts, ...cdParts, eocd]) {
    out.set(part, p);
    p += part.byteLength;
  }
  return out.buffer;
}

const PDF_SAMPLE = te.encode("%PDF-1.7\n1 0 obj\n<<>>\nendobj\n");

test("isUnsafeZipPath và isIgnoredZipEntry", () => {
  assert.equal(isUnsafeZipPath("../evil.pdf"), true);
  assert.equal(isUnsafeZipPath("a/../../b.pdf"), true);
  assert.equal(isUnsafeZipPath("/etc/passwd"), true);
  assert.equal(isUnsafeZipPath("C:\\windows\\a.pdf"), true);
  assert.equal(isUnsafeZipPath("folder/cv1.pdf"), false);

  assert.equal(isIgnoredZipEntry("__MACOSX/._cv1.pdf", false), true);
  assert.equal(isIgnoredZipEntry("folder/.DS_Store", false), true);
  assert.equal(isIgnoredZipEntry("empty_dir/", true), true);
  assert.equal(isIgnoredZipEntry("folder/cv1.pdf", false), false);
});

test("extractCvZip: giải nén STORE và DEFLATE, bỏ __MACOSX và thư mục rỗng", async () => {
  const zip = await buildZip([
    { name: "cvs/", data: new Uint8Array() },
    { name: "__MACOSX/._cv1.pdf", data: te.encode("junk") },
    { name: "cvs/.DS_Store", data: te.encode("junk") },
    { name: "cvs/cv1.pdf", data: PDF_SAMPLE, method: 0 },
    { name: "cvs/cv2.pdf", data: PDF_SAMPLE, method: 8 },
  ]);
  const res = await extractCvZip(zip);
  assert.equal(res.ok, true);
  if (res.ok) {
    assert.deepEqual(res.files.map((f) => f.name), ["cv1.pdf", "cv2.pdf"]);
    assert.deepEqual(res.files[0].bytes, PDF_SAMPLE);
    assert.deepEqual(res.files[1].bytes, PDF_SAMPLE);
  }
});

test("extractCvZip: chặn path traversal, file mã hóa, symlink và quá 50 tệp", async () => {
  const traversal = await buildZip([{ name: "../hack.pdf", data: PDF_SAMPLE }]);
  const r1 = await extractCvZip(traversal);
  assert.equal(r1.ok, false);
  if (!r1.ok) assert.match(r1.error, /path traversal/i);

  const encrypted = await buildZip([{ name: "secret.pdf", data: PDF_SAMPLE, flags: 0x01 }]);
  const r2 = await extractCvZip(encrypted);
  assert.equal(r2.ok, false);
  if (!r2.ok) assert.match(r2.error, /mật khẩu|mã hóa/i);

  const symlink = await buildZip([{ name: "link.pdf", data: PDF_SAMPLE, extAttr: (0o120777 << 16) >>> 0 }]);
  const r3 = await extractCvZip(symlink);
  assert.equal(r3.ok, false);
  if (!r3.ok) assert.match(r3.error, /symlink/i);

  const many = await buildZip(
    Array.from({ length: 51 }, (_, i) => ({ name: `cv_${i + 1}.pdf`, data: PDF_SAMPLE })),
  );
  const r4 = await extractCvZip(many);
  assert.equal(r4.ok, false);
  if (!r4.ok) assert.match(r4.error, /50/);
});

test("extractCvZip: chặn decompression bomb (tỉ lệ nén > 100 và giả mạo kích thước giải nén)", async () => {
  // 200 KB toàn số 0 nén bằng deflate còn vài trăm byte → ratio > 100
  const zeros = new Uint8Array(200 * 1024);
  const bombRatio = await buildZip([{ name: "bomb.pdf", data: zeros, method: 8 }]);
  const r1 = await extractCvZip(bombRatio);
  assert.equal(r1.ok, false);
  if (!r1.ok) assert.match(r1.error, /bomb|tỉ lệ nén/i);

  // Header khai 10 byte nhưng thực tế giải nén vượt maxFileBytes (100 byte trong test)
  const real200 = new Uint8Array(200).fill(65);
  const forged = await buildZip([{ name: "forged.pdf", data: real200, method: 8, overrideUncompSize: 10 }]);
  const r2 = await extractCvZip(forged, { maxFileBytes: 100 });
  assert.equal(r2.ok, false);
  if (!r2.ok) assert.match(r2.error, /bomb|vượt giới hạn/i);
});

test("extractCvZip: chặn ZIP sai checksum hoặc không phải ZIP", async () => {
  const badCrc = await buildZip([{ name: "cv.pdf", data: PDF_SAMPLE, overrideCrc: 0x12345678 }]);
  const r1 = await extractCvZip(badCrc);
  assert.equal(r1.ok, false);
  if (!r1.ok) assert.match(r1.error, /checksum|hỏng/i);

  const notZip = te.encode("not a zip file").buffer;
  const r2 = await extractCvZip(notZip);
  assert.equal(r2.ok, false);
});
