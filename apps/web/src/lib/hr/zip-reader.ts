// Giải nén ZIP an toàn phía trình duyệt / Node cho S6-T01 (US-24).
// Không cần thư viện ngoài: đọc Central Directory, dùng Web DecompressionStream("deflate-raw").
// Chặn path traversal, file mã hóa, symlink, decompression bomb, bỏ thư mục rỗng và __MACOSX.
import { CV_MAX_BYTES } from "../cv.ts";

export const ZIP_MAX_BYTES = 50 * 1024 * 1024; // 50 MiB file ZIP đầu vào
export const ZIP_MAX_FILES = 50;
export const ZIP_MAX_TOTAL_UNCOMPRESSED = 100 * 1024 * 1024; // 100 MiB tổng sau giải nén
const ZIP_MAX_RATIO = 100;
const ZIP_RATIO_MIN_UNCOMP = 64 * 1024;

const SIG_EOCD = 0x06054b50;
const SIG_CDFH = 0x02014b50;
const SIG_LFH = 0x04034b50;

export type ExtractedZipFile = {
  /** Tên tệp gọn (chỉ lấy basename, không giữ thư mục con). */
  name: string;
  /** Đường dẫn tương đối gốc trong ZIP (để phân biệt nếu trùng tên). */
  entryPath: string;
  bytes: Uint8Array;
};

export type ZipExtractResult =
  | { ok: true; files: ExtractedZipFile[] }
  | { ok: false; error: string };

const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[i] = c >>> 0;
  }
  return t;
})();

export function crc32(bytes: Uint8Array): number {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) {
    c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

/** Kiểm tra tên entry trong ZIP chống path traversal. */
export function isUnsafeZipPath(name: string): boolean {
  if (!name || name.includes("\0")) return true;
  if (name.startsWith("/") || name.startsWith("\\")) return true;
  if (/^[a-zA-Z]:/.test(name)) return true;
  const parts = name.split(/[/\\]+/);
  return parts.some((p) => p === "..");
}

/** Bỏ metadata hệ điều hành (__MACOSX, .DS_Store, Thumbs.db) và thư mục rỗng. */
export function isIgnoredZipEntry(name: string, isDir: boolean): boolean {
  if (isDir || name.endsWith("/") || name.endsWith("\\")) return true;
  const parts = name.split(/[/\\]+/).filter(Boolean);
  if (parts.length === 0) return true;
  if (parts.some((p) => p === "__MACOSX")) return true;
  const base = parts[parts.length - 1];
  if (base === ".DS_Store" || base === "Thumbs.db" || base === "desktop.ini" || base.startsWith("._")) {
    return true;
  }
  return false;
}

function findEocd(view: DataView): number {
  const minPos = Math.max(0, view.byteLength - 65_557);
  for (let pos = view.byteLength - 22; pos >= minPos; pos--) {
    if (view.getUint32(pos, true) === SIG_EOCD) {
      const commentLen = view.getUint16(pos + 20, true);
      if (pos + 22 + commentLen === view.byteLength) return pos;
    }
  }
  return -1;
}

/** Giải nén deflate-raw có giới hạn dung lượng cứng để chặn decompression bomb giả mạo header. */
async function inflateRawBounded(compressed: Uint8Array, maxBytes: number): Promise<Uint8Array | null> {
  const copy = new Uint8Array(compressed.byteLength);
  copy.set(compressed);
  const stream = new Blob([copy]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  const reader = stream.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if (value) {
        total += value.byteLength;
        if (total > maxBytes) {
          await reader.cancel();
          return null;
        }
        chunks.push(value);
      }
    }
  } finally {
    reader.releaseLock();
  }
  const out = new Uint8Array(total);
  let offset = 0;
  for (const c of chunks) {
    out.set(c, offset);
    offset += c.byteLength;
  }
  return out;
}

/**
 * Kiểm tra bảo mật và giải nén tệp ZIP chứa CV.
 * Chỉ giữ tệp thường (bỏ thư mục rỗng, __MACOSX); chặn path traversal, mã hóa, symlink, bomb và > 50 tệp.
 */
export async function extractCvZip(
  buffer: ArrayBuffer,
  opts: { maxFiles?: number; maxFileBytes?: number; maxTotalBytes?: number } = {},
): Promise<ZipExtractResult> {
  const maxFiles = opts.maxFiles ?? ZIP_MAX_FILES;
  const maxFileBytes = opts.maxFileBytes ?? CV_MAX_BYTES;
  const maxTotalBytes = opts.maxTotalBytes ?? ZIP_MAX_TOTAL_UNCOMPRESSED;

  if (buffer.byteLength === 0) {
    return { ok: false, error: "File ZIP rỗng." };
  }
  if (buffer.byteLength > ZIP_MAX_BYTES) {
    return { ok: false, error: "File ZIP quá lớn (tối đa 50 MB)." };
  }

  const view = new DataView(buffer);
  const bytes = new Uint8Array(buffer);
  const eocdPos = findEocd(view);
  if (eocdPos < 0) {
    return { ok: false, error: "File ZIP không hợp lệ hoặc bị hỏng." };
  }

  const totalEntries = view.getUint16(eocdPos + 10, true);
  const cdSize = view.getUint32(eocdPos + 12, true);
  const cdOffset = view.getUint32(eocdPos + 16, true);
  if (totalEntries === 0xffff || cdSize === 0xffffffff || cdOffset === 0xffffffff) {
    return { ok: false, error: "Không hỗ trợ file ZIP64 hoặc file ZIP quá lớn." };
  }
  if (cdOffset + cdSize > eocdPos) {
    return { ok: false, error: "Cấu trúc file ZIP bị hỏng." };
  }

  const decoder = new TextDecoder("utf-8", { fatal: false });
  const files: ExtractedZipFile[] = [];
  let totalUncompressed = 0;
  let pos = cdOffset;

  for (let i = 0; i < totalEntries; i++) {
    if (pos + 46 > cdOffset + cdSize || view.getUint32(pos, true) !== SIG_CDFH) {
      return { ok: false, error: "Cấu trúc mục trong file ZIP bị hỏng." };
    }
    const flags = view.getUint16(pos + 8, true);
    const method = view.getUint16(pos + 10, true);
    const expectedCrc = view.getUint32(pos + 16, true);
    const compSize = view.getUint32(pos + 20, true);
    const uncompSize = view.getUint32(pos + 24, true);
    const nameLen = view.getUint16(pos + 28, true);
    const extraLen = view.getUint16(pos + 30, true);
    const commentLen = view.getUint16(pos + 32, true);
    const extAttr = view.getUint32(pos + 38, true);
    const lfhOffset = view.getUint32(pos + 42, true);

    const nameEnd = pos + 46 + nameLen;
    if (nameEnd + extraLen + commentLen > cdOffset + cdSize) {
      return { ok: false, error: "Cấu trúc file ZIP bị cắt ngang." };
    }
    const entryName = decoder.decode(bytes.subarray(pos + 46, nameEnd));
    pos = nameEnd + extraLen + commentLen;

    const unixMode = (extAttr >>> 16) & 0o170000;
    const isSymlink = unixMode === 0o120000;
    const isDir = entryName.endsWith("/") || unixMode === 0o040000 || ((extAttr & 0x10) !== 0 && uncompSize === 0);

    if (isUnsafeZipPath(entryName)) {
      return { ok: false, error: "File ZIP chứa đường dẫn không an toàn (path traversal)." };
    }
    if (isSymlink) {
      return { ok: false, error: "File ZIP chứa liên kết tượng trưng (symlink) không được phép." };
    }
    if (isIgnoredZipEntry(entryName, isDir)) continue;

    if ((flags & 0x01) !== 0) {
      return { ok: false, error: "File ZIP có tệp được đặt mật khẩu / mã hóa. Hãy giải nén và nén lại không mật khẩu." };
    }
    if (method !== 0 && method !== 8) {
      return { ok: false, error: "File ZIP dùng thuật toán nén không hỗ trợ (chỉ nhận chuẩn ZIP thông thường)." };
    }

    if (files.length >= maxFiles) {
      return { ok: false, error: `File ZIP chứa quá ${maxFiles} tệp. Mỗi lô chỉ hỗ trợ tối đa ${maxFiles} CV.` };
    }

    if (uncompSize > maxFileBytes) {
      return { ok: false, error: `Tệp "${basename(entryName)}" trong ZIP vượt quá 5 MB.` };
    }
    if ((compSize === 0 && uncompSize > 0) || (uncompSize > ZIP_RATIO_MIN_UNCOMP && uncompSize / Math.max(compSize, 1) > ZIP_MAX_RATIO)) {
      return { ok: false, error: "File ZIP có tỉ lệ nén bất thường (nghi ngờ decompression bomb)." };
    }
    totalUncompressed += uncompSize;
    if (totalUncompressed > maxTotalBytes) {
      return { ok: false, error: "Tổng dung lượng giải nén của file ZIP vượt giới hạn an toàn (100 MB)." };
    }

    if (lfhOffset + 30 > view.byteLength || view.getUint32(lfhOffset, true) !== SIG_LFH) {
      return { ok: false, error: "Dữ liệu tệp trong ZIP bị hỏng." };
    }
    const lNameLen = view.getUint16(lfhOffset + 26, true);
    const lExtraLen = view.getUint16(lfhOffset + 28, true);
    const dataStart = lfhOffset + 30 + lNameLen + lExtraLen;
    if (dataStart + compSize > view.byteLength) {
      return { ok: false, error: "Dữ liệu tệp trong ZIP bị cắt ngang." };
    }

    const rawSlice = bytes.subarray(dataStart, dataStart + compSize);
    let content: Uint8Array;
    if (method === 0) {
      if (compSize > maxFileBytes) {
        return { ok: false, error: `Tệp "${basename(entryName)}" trong ZIP vượt quá 5 MB.` };
      }
      content = rawSlice.slice();
    } else {
      try {
        const inflated = await inflateRawBounded(rawSlice, maxFileBytes);
        if (!inflated) {
          return { ok: false, error: "Tệp trong ZIP vượt giới hạn dung lượng khi giải nén (nghi ngờ bomb)." };
        }
        content = inflated;
      } catch {
        return { ok: false, error: `Không giải nén được tệp "${basename(entryName)}" (file ZIP có thể bị hỏng).` };
      }
    }

    if (content.byteLength > maxFileBytes) {
      return { ok: false, error: `Tệp "${basename(entryName)}" trong ZIP vượt quá 5 MB.` };
    }
    if (crc32(content) !== expectedCrc) {
      return { ok: false, error: `Tệp "${basename(entryName)}" trong ZIP bị hỏng (sai checksum).` };
    }

    files.push({
      name: basename(entryName),
      entryPath: entryName,
      bytes: content,
    });
  }

  if (files.length === 0) {
    return { ok: false, error: "File ZIP không có tệp CV nào." };
  }
  return { ok: true, files };
}

function basename(path: string): string {
  const parts = path.split(/[/\\]+/).filter(Boolean);
  return parts[parts.length - 1] ?? path;
}
