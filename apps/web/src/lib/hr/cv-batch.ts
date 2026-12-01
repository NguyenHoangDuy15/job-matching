// Helper thuần cho luồng HR tải CV theo lô (S6-T01, US-24).
// Chạy được cả trên trình duyệt và `node --test` (import có đuôi .ts).
import { sha256Hex } from "../cv.ts";
import { CV_HEAD_BYTES, CV_TYPES, checkCvFile, type CvKind } from "../cv-file.ts";
import { extractCvZip, ZIP_MAX_FILES } from "./zip-reader.ts";

export const BATCH_MAX_FILES = ZIP_MAX_FILES; // 50
export const BATCH_CONCURRENCY = 3;
export const BATCH_ACCEPT = `.pdf,.docx,.zip,${CV_TYPES.pdf},${CV_TYPES.docx},application/zip,application/x-zip-compressed`;

/** Đường dẫn bắt buộc trong bucket `cvs`: o/{orgId}/{jobId}/{cvId}.{ext}. */
export function hrCvStoragePath(orgId: string, jobId: number, cvId: string, ext: CvKind): string {
  return `o/${orgId}/${jobId}/${cvId}.${ext}`;
}

export type PreparedBatchItem =
  | {
      localId: string;
      name: string;
      size: number;
      status: "ready";
      file: File;
      kind: CvKind;
      mime: string;
      sha256: string;
    }
  | {
      localId: string;
      name: string;
      size: number;
      status: "duplicate";
      error: string;
      sha256: string;
    }
  | {
      localId: string;
      name: string;
      size: number;
      status: "invalid";
      error: string;
    };

export type PrepareBatchResult =
  | { ok: true; fromZip: boolean; zipName: string | null; items: PreparedBatchItem[] }
  | { ok: false; error: string };

function isZipName(name: string): boolean {
  return name.toLowerCase().endsWith(".zip");
}

/**
 * Kiểm tra danh sách tệp HR chọn:
 * - Nhiều file .pdf/.docx HOẶC đúng một file .zip (không trộn .zip với file khác).
 * - Tối đa 50 file; từng file qua checkCvFile (đuôi, kích thước ≤ 5 MB, magic bytes).
 * - Tính SHA-256 và đánh dấu trùng lặp ngay trong cùng lô để không tải trùng.
 */
export async function prepareBatchFiles(
  selected: readonly File[],
  makeId: () => string = () => crypto.randomUUID(),
): Promise<PrepareBatchResult> {
  if (selected.length === 0) {
    return { ok: false, error: "Hãy chọn ít nhất 1 file CV (PDF, DOCX) hoặc 1 file ZIP." };
  }

  const zips = selected.filter((f) => isZipName(f.name));
  if (zips.length > 1) {
    return { ok: false, error: "Chỉ hỗ trợ tải từng file ZIP một. Hãy chọn đúng 1 file ZIP." };
  }
  if (zips.length === 1 && selected.length > 1) {
    return { ok: false, error: "Không trộn file ZIP với file lẻ. Hãy chọn hoặc 1 file ZIP, hoặc nhiều file PDF/DOCX." };
  }

  let rawFiles: File[];
  let fromZip = false;
  let zipName: string | null = null;

  if (zips.length === 1) {
    fromZip = true;
    zipName = zips[0].name;
    const buf = await zips[0].arrayBuffer();
    const extracted = await extractCvZip(buf, { maxFiles: BATCH_MAX_FILES });
    if (!extracted.ok) return { ok: false, error: extracted.error };
    rawFiles = extracted.files.map((f) => {
      const copy = new Uint8Array(f.bytes.byteLength);
      copy.set(f.bytes);
      return new File([copy], f.name);
    });
  } else {
    if (selected.length > BATCH_MAX_FILES) {
      return {
        ok: false,
        error: `Bạn đã chọn ${selected.length} tệp. Mỗi lô chỉ hỗ trợ tối đa ${BATCH_MAX_FILES} CV.`,
      };
    }
    rawFiles = [...selected];
  }

  const seenSha = new Map<string, string>();
  const items: PreparedBatchItem[] = [];

  for (const f of rawFiles) {
    const localId = makeId();
    const head = new Uint8Array(await f.slice(0, CV_HEAD_BYTES).arrayBuffer());
    const check = checkCvFile({ name: f.name, size: f.size }, head);
    if (!check.ok) {
      items.push({ localId, name: f.name, size: f.size, status: "invalid", error: check.error });
      continue;
    }
    const sha256 = await sha256Hex(await f.arrayBuffer());
    const first = seenSha.get(sha256);
    if (first) {
      items.push({
        localId,
        name: f.name,
        size: f.size,
        status: "duplicate",
        error: `Trùng nội dung với "${first}" trong cùng lô.`,
        sha256,
      });
      continue;
    }
    seenSha.set(sha256, f.name);
    items.push({
      localId,
      name: f.name,
      size: f.size,
      status: "ready",
      file: f,
      kind: check.kind,
      mime: check.mime,
      sha256,
    });
  }

  return { ok: true, fromZip, zipName, items };
}

/** Chạy song song giới hạn `limit` tác vụ cùng lúc, giữ lỗi độc lập từng phần tử. */
export async function runWithConcurrency<T>(
  items: readonly T[],
  limit: number,
  worker: (item: T) => Promise<void>,
): Promise<void> {
  const max = Math.max(1, Math.min(limit, items.length));
  let cursor = 0;
  async function next() {
    while (cursor < items.length) {
      const i = cursor++;
      await worker(items[i]);
    }
  }
  await Promise.all(Array.from({ length: max }, () => next()));
}

/** Dịch mã lỗi RPC api.hr_create_cv_batch / api.hr_register_batch_cv (migration 0033) sang tiếng Việt. */
export function hrBatchErrorMessage(
  err: { code?: string | null; message?: string | null } | null | undefined,
): string {
  switch (err?.code) {
    case "42501":
      return "Bạn không có quyền tải lô CV (tài khoản cần được duyệt là nhà tuyển dụng).";
    case "P0002":
      return "Không tìm thấy JD hoặc lô CV thuộc công ty của bạn.";
    case "23505":
      return "CV này đã tồn tại trong JD (trùng nội dung).";
    case "23514":
      return err.message && /điều khoản|đồng ý/i.test(err.message)
        ? err.message
        : "Cần xác nhận đồng ý xử lý CV trước khi tải lên.";
    case "53400":
      return `Lô đã đạt giới hạn tối đa ${BATCH_MAX_FILES} CV.`;
    case "55000":
      return "Chưa thấy file trên Storage, hãy thử tải lại file này.";
    case "22023":
      return "Thông tin tệp hoặc lô CV chưa hợp lệ.";
    case "PGRST202":
      return "Database chưa có migration 0033 (api.hr_create_cv_batch). Báo nhóm chạy migration rồi thử lại.";
    default:
      return "Chưa đăng ký được CV, hãy thử lại.";
  }
}
