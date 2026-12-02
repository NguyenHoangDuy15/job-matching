// Helper thuần cho màn hình tiến độ xử lý lô CV (S6-T03, US-24).
// Nguồn: api.v_hr_cv_batch_progress (migration 0035) + Supabase Realtime trên app.cvs.
// Tuyệt đối không hiển thị đường dẫn Storage nội bộ và không render raw exception từ worker.

export type BatchStatus = "uploading" | "processing" | "completed" | "completed_with_errors";
export type CvParseStatus = "queued" | "parsing" | "parsed" | "failed";

export type BatchSummaryRow = {
  batch_id: string;
  job_id: number | string;
  job_title: string;
  file_count: number;
  status: BatchStatus;
  created_at: string;
  completed_at: string | null;
  total_registered: number;
  queued_count: number;
  parsing_count: number;
  parsed_count: number;
  failed_count: number;
};

export type BatchProgressRow = {
  batch_id: string;
  job_id: number | string;
  batch_file_count: number;
  batch_status: BatchStatus;
  batch_created_at: string;
  batch_completed_at: string | null;
  cv_id: string | null;
  display_name: string | null;
  size_bytes: number | null;
  parse_status: CvParseStatus | null;
  parse_error: string | null;
  created_at: string | null;
  parse_started_at: string | null;
};

export type BatchFileItem = {
  cvId: string;
  displayName: string;
  sizeBytes: number | null;
  status: CvParseStatus;
  parseError: string | null;
  createdAt: string | null;
};

export type BatchMeta = {
  batchId: string;
  jobId: number;
  fileCount: number;
  status: BatchStatus;
  createdAt: string;
  completedAt: string | null;
};

export type BatchProgressSummary = {
  total: number;
  processed: number;
  inProgress: number;
  queued: number;
  parsing: number;
  parsed: number;
  failed: number;
  progressPct: number;
  isTerminal: boolean;
  derivedStatus: BatchStatus;
};

export const BATCH_STATUS_LABEL: Record<BatchStatus, string> = {
  uploading: "Đang tải lên",
  processing: "Đang xử lý",
  completed: "Hoàn thành",
  completed_with_errors: "Hoàn thành (có file lỗi)",
};

export const BATCH_STATUS_CLASS: Record<BatchStatus, string> = {
  uploading: "bg-muted text-muted-foreground",
  processing: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200",
  completed: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
  completed_with_errors: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
};

export const CV_STATUS_LABEL: Record<CvParseStatus, string> = {
  queued: "Chờ xử lý",
  parsing: "Đang đọc CV",
  parsed: "Thành công",
  failed: "Thất bại",
};

export type ParseErrorInfo = {
  message: string;
  hint: string;
  retryable: boolean;
};

const PARSE_ERROR_MAP: Record<string, ParseErrorInfo> = {
  unsupported_type: {
    message: "Định dạng file không được hỗ trợ.",
    hint: "Chỉ hỗ trợ file PDF hoặc DOCX chuẩn.",
    retryable: false,
  },
  corrupt_file: {
    message: "File CV bị hỏng hoặc không mở được.",
    hint: "Kiểm tra lại file gốc hoặc xuất lại PDF/DOCX rồi tải lên.",
    retryable: true,
  },
  ocr_required: {
    message: "File PDF dạng ảnh scan, chưa đọc được chữ.",
    hint: "Yêu cầu ứng viên gửi file PDF có chữ hoặc DOCX.",
    retryable: false,
  },
  unreadable_text: {
    message: "Không trích xuất được nội dung văn bản từ CV.",
    hint: "File có thể bị lỗi font hoặc toàn hình ảnh.",
    retryable: false,
  },
  encrypted: {
    message: "File CV đang được đặt mật khẩu bảo vệ.",
    hint: "Gỡ mật khẩu file rồi tải lại.",
    retryable: false,
  },
  empty_file: {
    message: "File CV rỗng, không có nội dung.",
    hint: "Kiểm tra lại file trước khi tải lên.",
    retryable: false,
  },
  file_too_large: {
    message: "File vượt quá giới hạn 5 MB.",
    hint: "Nén nhỏ file dưới 5 MB rồi tải lại.",
    retryable: false,
  },
  hash_mismatch: {
    message: "File tải về không khớp mã kiểm tra toàn vẹn.",
    hint: "Bấm Thử lại hoặc tải lại file CV này.",
    retryable: true,
  },
  file_not_found: {
    message: "Không tìm thấy tệp CV trên hệ thống lưu trữ.",
    hint: "File có thể đã bị xóa; hãy tải lại CV này.",
    retryable: false,
  },
  tenant_mismatch: {
    message: "Tệp không hợp lệ với lô CV hiện tại.",
    hint: "Tải lại CV trong đúng JD của công ty.",
    retryable: false,
  },
  retry_exhausted: {
    message: "Xử lý thất bại sau nhiều lần thử tự động.",
    hint: "Bạn có thể bấm Thử lại hoặc kiểm tra file gốc.",
    retryable: true,
  },
  timeout: {
    message: "Đọc CV quá thời gian cho phép.",
    hint: "Bấm Thử lại hoặc xuất lại file PDF nhẹ hơn.",
    retryable: true,
  },
  parse_timeout: {
    message: "Đọc CV quá thời gian cho phép.",
    hint: "Bấm Thử lại hoặc xuất lại file PDF nhẹ hơn.",
    retryable: true,
  },
  storage_unavailable: {
    message: "Tạm thời không tải được file từ hệ thống lưu trữ.",
    hint: "Bấm Thử lại sau ít giây.",
    retryable: true,
  },
  embedder_unavailable: {
    message: "Dịch vụ phân tích ngữ nghĩa tạm bận.",
    hint: "Bấm Thử lại sau ít giây.",
    retryable: true,
  },
};

const DEFAULT_PARSE_ERROR: ParseErrorInfo = {
  message: "Chưa đọc được CV do lỗi xử lý.",
  hint: "Bấm Thử lại hoặc kiểm tra lại file gốc.",
  retryable: true,
};

/**
 * Ánh xạ mã lỗi `parse_error` sang câu tiếng Việt cố định.
 * Không bao giờ trả nguyên văn chuỗi exception từ worker lên giao diện.
 */
export function mapParseErrorVi(code: string | null | undefined): ParseErrorInfo {
  if (!code) return DEFAULT_PARSE_ERROR;
  const key = code.trim().toLowerCase();
  return PARSE_ERROR_MAP[key] ?? DEFAULT_PARSE_ERROR;
}

/** Chuyển kết quả view api.v_hr_cv_batch_progress thành meta + danh sách file không trùng cvId. */
export function rowsToBatchSnapshot(rows: readonly BatchProgressRow[]): {
  meta: BatchMeta;
  items: BatchFileItem[];
} | null {
  if (rows.length === 0) return null;
  const first = rows[0];
  const meta: BatchMeta = {
    batchId: first.batch_id,
    jobId: Number(first.job_id),
    fileCount: Math.max(1, Number(first.batch_file_count) || 1),
    status: first.batch_status,
    createdAt: first.batch_created_at,
    completedAt: first.batch_completed_at,
  };
  const seen = new Set<string>();
  const items: BatchFileItem[] = [];
  for (const r of rows) {
    if (!r.cv_id || !r.parse_status || seen.has(r.cv_id)) continue;
    seen.add(r.cv_id);
    items.push({
      cvId: r.cv_id,
      displayName: r.display_name?.trim() || "CV ứng viên",
      sizeBytes: r.size_bytes,
      status: r.parse_status,
      parseError: r.parse_error,
      createdAt: r.created_at,
    });
  }
  return { meta, items };
}

/**
 * Tổng hợp số liệu tiến độ lô:
 * - Tổng các trạng thái luôn bằng số file đã đăng ký (`total <= fileCount` khi đăng ký đủ).
 * - Khi mọi file đã ở trạng thái terminal (`parsed` hoặc `failed`), progressPct luôn = 100%.
 */
export function summarizeBatch(
  items: readonly BatchFileItem[],
  fileCount: number,
): BatchProgressSummary {
  let queued = 0;
  let parsing = 0;
  let parsed = 0;
  let failed = 0;
  for (const item of items) {
    if (item.status === "queued") queued += 1;
    else if (item.status === "parsing") parsing += 1;
    else if (item.status === "parsed") parsed += 1;
    else failed += 1;
  }

  const registered = items.length;
  const cappedFileCount = Math.max(fileCount, registered);
  const processed = parsed + failed;
  const inProgress = queued + parsing;
  const isTerminal = registered > 0 && inProgress === 0;

  let derivedStatus: BatchStatus;
  if (registered === 0) derivedStatus = "uploading";
  else if (inProgress > 0) derivedStatus = "processing";
  else if (failed > 0) derivedStatus = "completed_with_errors";
  else derivedStatus = "completed";

  const progressPct = isTerminal
    ? 100
    : cappedFileCount > 0
      ? Math.min(99, Math.round((processed / cappedFileCount) * 100))
      : 0;

  return {
    total: registered,
    processed,
    inProgress,
    queued,
    parsing,
    parsed,
    failed,
    progressPct,
    isTerminal,
    derivedStatus,
  };
}

export type RealtimeCvPatch = {
  cvId: string;
  status: CvParseStatus;
  parseError?: string | null;
  displayName?: string | null;
  sizeBytes?: number | null;
  createdAt?: string | null;
};

/**
 * Gộp sự kiện Realtime của `app.cvs` vào danh sách hiện tại:
 * cập nhật tại chỗ theo `cvId`, không bao giờ sinh dòng trùng lặp.
 */
export function mergeRealtimeCvUpdate(
  items: readonly BatchFileItem[],
  patch: RealtimeCvPatch,
): BatchFileItem[] {
  const idx = items.findIndex((x) => x.cvId === patch.cvId);
  if (idx >= 0) {
    const prev = items[idx];
    const next: BatchFileItem = {
      ...prev,
      status: patch.status,
      parseError: patch.parseError !== undefined ? patch.parseError : prev.parseError,
      displayName: patch.displayName?.trim() || prev.displayName,
      sizeBytes: patch.sizeBytes !== undefined && patch.sizeBytes !== null ? patch.sizeBytes : prev.sizeBytes,
    };
    const out = [...items];
    out[idx] = next;
    return out;
  }
  return [
    ...items,
    {
      cvId: patch.cvId,
      displayName: patch.displayName?.trim() || "CV ứng viên",
      sizeBytes: patch.sizeBytes ?? null,
      status: patch.status,
      parseError: patch.parseError ?? null,
      createdAt: patch.createdAt ?? null,
    },
  ];
}

/** Dịch lỗi RPC api.hr_retry_batch_cv (migration 0035) sang tiếng Việt. */
export function retryBatchCvErrorMessage(
  err: { code?: string | null; message?: string | null } | null | undefined,
): string {
  switch (err?.code) {
    case "42501":
      return "Bạn không có quyền thử lại CV này.";
    case "P0002":
      return "Không tìm thấy CV trong lô của công ty bạn.";
    case "55000":
      return "CV này không còn ở trạng thái lỗi nên không cần thử lại.";
    case "PGRST202":
      return "Database chưa có migration 0035 (api.hr_retry_batch_cv).";
    default:
      return "Chưa gửi thử lại được, hãy thử lại sau ít giây.";
  }
}
