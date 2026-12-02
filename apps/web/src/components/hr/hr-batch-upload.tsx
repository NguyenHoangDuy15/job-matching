"use client";

import {
  AlertTriangle,
  CheckCircle2,
  FileArchive,
  FileText,
  LoaderCircle,
  RotateCw,
  UploadCloud,
  X,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useId, useMemo, useRef, useState } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { CV_BUCKET } from "@/lib/cv";
import { formatBytes, type CvKind } from "@/lib/cv-file";
import { uploadToStorage } from "@/lib/cv-upload";
import {
  BATCH_ACCEPT,
  BATCH_CONCURRENCY,
  BATCH_MAX_FILES,
  hrBatchErrorMessage,
  hrCvStoragePath,
  prepareBatchFiles,
  runWithConcurrency,
} from "@/lib/hr/cv-batch";
import { requestCvParse } from "@/lib/hr/cv-parse-trigger";
import { JOB_STATUS_CLASS, JOB_STATUS_LABEL, type JobUiStatus } from "@/lib/hr/my-jobs";
import { createClient } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";

// S6-T01 · US-24: HR tải nhiều CV (.pdf/.docx) hoặc 1 file .zip (tối đa 50 file, mỗi file ≤ 5 MB).
// Quy trình từng file: tải lên cvs/o/{org_id}/{job_id}/{cv_id}.{ext} → gọi api.hr_register_batch_cv (queued).
// Nếu bước đăng ký DB lỗi (hoặc trùng sha256 trong JD), tự xóa object Storage vừa tải để tránh file mồ côi.

type RowState =
  | {
      localId: string;
      name: string;
      size: number;
      status: "ready";
      file: File;
      kind: CvKind;
      mime: string;
      sha256: string;
      progress: number;
    }
  | {
      localId: string;
      name: string;
      size: number;
      status: "uploading";
      file: File;
      kind: CvKind;
      mime: string;
      sha256: string;
      progress: number;
    }
  | {
      localId: string;
      name: string;
      size: number;
      status: "queued";
      cvId: string;
    }
  | {
      localId: string;
      name: string;
      size: number;
      status: "failed";
      file: File;
      kind: CvKind;
      mime: string;
      sha256: string;
      error: string;
    }
  | {
      localId: string;
      name: string;
      size: number;
      status: "duplicate";
      error: string;
    }
  | {
      localId: string;
      name: string;
      size: number;
      status: "invalid";
      error: string;
    };

export function HrBatchUpload({
  jobId,
  jobTitle,
  jobStatus,
  termsVersion,
  termsSummary,
}: {
  jobId: number;
  jobTitle: string;
  jobStatus: JobUiStatus;
  termsVersion: string;
  termsSummary: string | null;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const consentId = useId();

  const [over, setOver] = useState(false);
  const [inspecting, setInspecting] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  const [zipName, setZipName] = useState<string | null>(null);
  const [rows, setRows] = useState<RowState[]>([]);
  const [consent, setConsent] = useState(false);

  const [batchId, setBatchId] = useState<string | null>(null);
  const [orgId, setOrgId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [batchError, setBatchError] = useState<string | null>(null);

  const counts = useMemo(() => {
    let ready = 0;
    let active = 0;
    let queued = 0;
    let failed = 0;
    let duplicate = 0;
    let invalid = 0;
    for (const r of rows) {
      if (r.status === "ready") ready += 1;
      else if (r.status === "uploading") active += 1;
      else if (r.status === "queued") queued += 1;
      else if (r.status === "failed") failed += 1;
      else if (r.status === "duplicate") duplicate += 1;
      else invalid += 1;
    }
    return { ready, active, queued, failed, duplicate, invalid, total: rows.length };
  }, [rows]);

  async function handleSelect(fileList: FileList | null) {
    if (!fileList || fileList.length === 0 || uploading) return;
    setInspecting(true);
    setPickError(null);
    setBatchError(null);
    setBatchId(null);
    setOrgId(null);
    try {
      const prepared = await prepareBatchFiles(Array.from(fileList));
      if (!prepared.ok) {
        setPickError(prepared.error);
        setRows([]);
        setZipName(null);
        return;
      }
      setZipName(prepared.zipName);
      setRows(
        prepared.items.map((item): RowState => {
          if (item.status === "ready") return { ...item, progress: 0 };
          return item;
        }),
      );
    } catch {
      setPickError("Không đọc được tệp đã chọn. Hãy kiểm tra lại định dạng và thử lại.");
      setRows([]);
      setZipName(null);
    } finally {
      setInspecting(false);
    }
  }

  function removeRow(localId: string) {
    if (uploading) return;
    setRows((prev) => prev.filter((r) => r.localId !== localId));
  }

  function clearAll() {
    if (uploading) return;
    setRows([]);
    setZipName(null);
    setPickError(null);
    setBatchError(null);
    setBatchId(null);
    setOrgId(null);
  }

  async function uploadSingle(
    target: Extract<RowState, { status: "ready" | "failed" }>,
    activeBatchId: string,
    activeOrgId: string,
    accessToken: string,
  ) {
    const supabase = createClient();
    const cvId = crypto.randomUUID();
    const path = hrCvStoragePath(activeOrgId, jobId, cvId, target.kind);

    setRows((prev) =>
      prev.map((r) =>
        r.localId === target.localId
          ? {
              localId: target.localId,
              name: target.name,
              size: target.size,
              status: "uploading",
              file: target.file,
              kind: target.kind,
              mime: target.mime,
              sha256: target.sha256,
              progress: 0,
            }
          : r,
      ),
    );

    let uploadedObject = false;
    try {
      await uploadToStorage({
        path,
        file: target.file,
        mime: target.mime,
        accessToken,
        onProgress: (percent) => {
          setRows((prev) =>
            prev.map((r) => (r.localId === target.localId && r.status === "uploading" ? { ...r, progress: percent } : r)),
          );
        },
      });
      uploadedObject = true;

      const { error } = await supabase.schema("api").rpc("hr_register_batch_cv", {
        p_batch_id: activeBatchId,
        p_cv_id: cvId,
        p_storage_path: path,
        p_file_sha256: target.sha256,
        p_mime: target.mime,
        p_size_bytes: target.size,
        p_label: target.name,
        p_consent_version: termsVersion,
      });

      if (error) {
        // Dọn file mồ côi trong Storage khi DB từ chối (gồm cả lỗi trùng 23505)
        await supabase.storage.from(CV_BUCKET).remove([path]);
        if (error.code === "23505") {
          setRows((prev) =>
            prev.map((r) =>
              r.localId === target.localId
                ? { localId: target.localId, name: target.name, size: target.size, status: "duplicate", error: hrBatchErrorMessage(error) }
                : r,
            ),
          );
          return;
        }
        setRows((prev) =>
          prev.map((r) =>
            r.localId === target.localId
              ? {
                  localId: target.localId,
                  name: target.name,
                  size: target.size,
                  status: "failed",
                  file: target.file,
                  kind: target.kind,
                  mime: target.mime,
                  sha256: target.sha256,
                  error: hrBatchErrorMessage(error),
                }
              : r,
          ),
        );
        return;
      }

      setRows((prev) =>
        prev.map((r) =>
          r.localId === target.localId
            ? { localId: target.localId, name: target.name, size: target.size, status: "queued", cvId }
            : r,
        ),
      );
    } catch (err) {
      if (uploadedObject) {
        await supabase.storage.from(CV_BUCKET).remove([path]).catch(() => {});
      }
      const message = err instanceof Error && err.message ? err.message : "Tải lên thất bại, hãy thử lại.";
      setRows((prev) =>
        prev.map((r) =>
          r.localId === target.localId
            ? {
                localId: target.localId,
                name: target.name,
                size: target.size,
                status: "failed",
                file: target.file,
                kind: target.kind,
                mime: target.mime,
                sha256: target.sha256,
                error: message,
              }
            : r,
        ),
      );
    }
  }

  async function ensureSessionToken(): Promise<string | null> {
    const supabase = createClient();
    const { data } = await supabase.auth.getSession();
    if (data.session?.access_token) return data.session.access_token;
    const refreshed = await supabase.auth.refreshSession();
    return refreshed.data.session?.access_token ?? null;
  }

  async function startUpload(onlyLocalId?: string) {
    if (uploading) return;
    if (!consent) {
      setBatchError("Bạn cần xác nhận đã có sự đồng ý xử lý CV trước khi tải lên.");
      return;
    }

    const targets = rows.filter(
      (r): r is Extract<RowState, { status: "ready" | "failed" }> =>
        (r.status === "ready" || r.status === "failed") && (!onlyLocalId || r.localId === onlyLocalId),
    );
    if (targets.length === 0) return;

    setUploading(true);
    setBatchError(null);
    try {
      const token = await ensureSessionToken();
      if (!token) {
        setBatchError("Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại rồi thử lại.");
        return;
      }

      let activeBatchId = batchId;
      let activeOrgId = orgId;
      if (!activeBatchId || !activeOrgId) {
        const { data, error } = await createClient()
          .schema("api")
          .rpc("hr_create_cv_batch", { p_job_id: jobId, p_file_count: targets.length });
        if (error) {
          setBatchError(hrBatchErrorMessage(error));
          return;
        }
        const out = data as { id?: string; org_id?: string } | null;
        if (!out?.id || !out?.org_id) {
          setBatchError("Không khởi tạo được lô CV. Hãy thử lại.");
          return;
        }
        activeBatchId = out.id;
        activeOrgId = out.org_id;
        setBatchId(activeBatchId);
        setOrgId(activeOrgId);
      }

      await runWithConcurrency(targets, BATCH_CONCURRENCY, (item) =>
        uploadSingle(item, activeBatchId!, activeOrgId!, token),
      );
      // S6-D06: báo worker đọc lô chạy ngay; lỗi không chặn (lượt chạy định kỳ 5 phút sẽ xử lý)
      void requestCvParse(activeBatchId, token);
    } finally {
      setUploading(false);
    }
  }

  const canUpload = !uploading && !inspecting && consent && counts.ready + counts.failed > 0;
  const doneAll = batchId !== null && !uploading && counts.ready === 0 && counts.active === 0;

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium">{jobTitle}</span>
          <span
            className={cn(
              "inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium",
              JOB_STATUS_CLASS[jobStatus],
            )}
          >
            {JOB_STATUS_LABEL[jobStatus]}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link href={`/hr/tin-tuyen-dung/${jobId}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
            Xem / sửa JD
          </Link>
          <Link href="/hr/tin-tuyen-dung" className={buttonVariants({ variant: "ghost", size: "sm" })}>
            ← Tin tuyển dụng
          </Link>
        </div>
      </div>

      {/* Khu vực chọn file hoặc ZIP */}
      <section aria-label="Chọn tệp CV theo lô" className="grid gap-3">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!uploading) setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            void handleSelect(e.dataTransfer.files);
          }}
          className={cn(
            "grid justify-items-center gap-2 rounded-lg border-2 border-dashed p-8 text-center text-sm",
            over && "border-primary bg-primary/5",
            uploading && "pointer-events-none opacity-60",
          )}
        >
          <UploadCloud className="size-8 text-muted-foreground" aria-hidden />
          <p className="font-medium">Kéo thả nhiều file CV hoặc 1 file ZIP vào đây</p>
          <p className="text-xs text-muted-foreground">
            Hỗ trợ PDF, DOCX (tối đa 5 MB mỗi file) hoặc 1 file ZIP (sau giải nén tối đa {BATCH_MAX_FILES} CV).
          </p>
          <div className="mt-1 flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={uploading || inspecting}
              onClick={() => inputRef.current?.click()}
            >
              {inspecting && <LoaderCircle className="animate-spin" aria-hidden />}
              {inspecting ? "Đang kiểm tra tệp…" : "Chọn file CV / ZIP"}
            </Button>
            {rows.length > 0 && !uploading && (
              <Button type="button" variant="ghost" size="sm" onClick={clearAll}>
                Chọn lại
              </Button>
            )}
          </div>
          <input
            ref={inputRef}
            type="file"
            multiple
            accept={BATCH_ACCEPT}
            className="sr-only"
            aria-label="Chọn nhiều file CV hoặc một file ZIP"
            onChange={(e) => {
              void handleSelect(e.target.files);
              e.target.value = "";
            }}
          />
        </div>

        {pickError && (
          <Alert variant="destructive">
            <XCircle aria-hidden />
            <AlertTitle>Không thể nhận tệp đã chọn</AlertTitle>
            <AlertDescription>{pickError}</AlertDescription>
          </Alert>
        )}
      </section>

      {/* Danh sách tệp trong lô */}
      {rows.length > 0 && (
        <section aria-label="Danh sách tệp CV trong lô" className="grid gap-4 rounded-lg border p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              {zipName && (
                <span className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs font-medium">
                  <FileArchive className="size-3.5" aria-hidden />
                  {zipName}
                </span>
              )}
              <span className="font-semibold">Tổng {counts.total} tệp</span>
              <span className="text-xs text-muted-foreground">
                · {counts.ready} sẵn sàng · {counts.queued} đã vào hàng đợi
                {counts.duplicate > 0 ? ` · ${counts.duplicate} trùng` : ""}
                {counts.invalid > 0 ? ` · ${counts.invalid} không hợp lệ` : ""}
                {counts.failed > 0 ? ` · ${counts.failed} lỗi tải` : ""}
              </span>
            </div>
            {counts.failed > 0 && !uploading && (
              <Button type="button" variant="outline" size="xs" onClick={() => void startUpload()}>
                <RotateCw className="size-3.5" aria-hidden />
                Thử lại {counts.failed} file lỗi
              </Button>
            )}
          </div>

          <ul className="grid max-h-[420px] divide-y overflow-auto rounded-lg border text-sm">
            {rows.map((r) => (
              <li key={r.localId} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-2">
                <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{r.name}</p>
                  <p className="text-xs text-muted-foreground">{formatBytes(r.size)}</p>
                  {(r.status === "invalid" || r.status === "duplicate" || r.status === "failed") && (
                    <p
                      className={cn(
                        "mt-0.5 text-xs",
                        r.status === "duplicate"
                          ? "text-amber-700 dark:text-amber-300"
                          : "text-destructive",
                      )}
                    >
                      {r.error}
                    </p>
                  )}
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  {r.status === "ready" && (
                    <>
                      <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                        Sẵn sàng
                      </span>
                      {!uploading && !batchId && (
                        <button
                          type="button"
                          onClick={() => removeRow(r.localId)}
                          aria-label={`Bỏ tệp ${r.name}`}
                          className="grid size-6 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
                        >
                          <X className="size-3.5" aria-hidden />
                        </button>
                      )}
                    </>
                  )}
                  {r.status === "uploading" && (
                    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-primary tabular-nums">
                      <LoaderCircle className="size-3.5 animate-spin" aria-hidden />
                      {r.progress}%
                    </span>
                  )}
                  {r.status === "queued" && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">
                      <CheckCircle2 className="size-3" aria-hidden />
                      Đã vào hàng đợi
                    </span>
                  )}
                  {r.status === "duplicate" && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900 dark:bg-amber-950 dark:text-amber-200">
                      <AlertTriangle className="size-3" aria-hidden />
                      Trùng lặp
                    </span>
                  )}
                  {r.status === "invalid" && (
                    <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-medium text-red-800 dark:bg-red-950 dark:text-red-200">
                      Không hợp lệ
                    </span>
                  )}
                  {r.status === "failed" && (
                    <Button
                      type="button"
                      variant="outline"
                      size="xs"
                      disabled={uploading}
                      onClick={() => void startUpload(r.localId)}
                    >
                      <RotateCw className="size-3" aria-hidden />
                      Thử lại
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>

          {/* Xác nhận đồng ý xử lý dữ liệu CV */}
          <label htmlFor={consentId} className="flex cursor-pointer items-start gap-2.5 rounded-lg border bg-muted/30 p-3 text-sm">
            <input
              id={consentId}
              type="checkbox"
              className="mt-1 size-4 shrink-0"
              checked={consent}
              disabled={uploading}
              onChange={(e) => {
                setConsent(e.target.checked);
                if (e.target.checked) setBatchError(null);
              }}
            />
            <span className="grid gap-0.5">
              <span className="font-medium">
                Tôi xác nhận công ty đã có sự đồng ý xử lý dữ liệu CV từ ứng viên theo Điều khoản ({termsVersion}).
              </span>
              {termsSummary && <span className="text-xs text-muted-foreground">{termsSummary}</span>}
              <span className="text-xs text-muted-foreground">
                CV ứng viên chỉ thuộc công ty bạn và sẽ tự động lên lịch xóa sau 30 ngày trừ khi được đánh dấu giữ lại.
              </span>
            </span>
          </label>

          {batchError && (
            <Alert variant="destructive">
              <XCircle aria-hidden />
              <AlertTitle>Chưa thể tải lô CV</AlertTitle>
              <AlertDescription>{batchError}</AlertDescription>
            </Alert>
          )}

          {doneAll && batchId && (
            <Alert>
              <CheckCircle2 aria-hidden />
              <AlertTitle>
                Đã tải lên {counts.queued} CV vào hàng đợi xử lý
                {counts.failed > 0 ? ` (${counts.failed} file lỗi có thể thử lại)` : ""}
              </AlertTitle>
              <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  Mã lô: <code className="font-mono text-xs">{batchId}</code>.
                  {counts.duplicate > 0 && ` Đã bỏ qua ${counts.duplicate} file trùng nội dung trong JD.`}
                </span>
                <Link
                  href={`/hr/tin-tuyen-dung/${jobId}/lo-cv/${batchId}`}
                  className={buttonVariants({ size: "xs" })}
                >
                  Xem tiến độ xử lý lô →
                </Link>
              </AlertDescription>
            </Alert>
          )}

          <div className="flex flex-wrap items-center justify-end gap-2 border-t pt-3">
            {batchId && (
              <Link
                href={`/hr/tin-tuyen-dung/${jobId}/lo-cv/${batchId}`}
                className={buttonVariants({ variant: "outline", size: "sm" })}
              >
                Theo dõi tiến độ lô
              </Link>
            )}
            <Button type="button" disabled={!canUpload} onClick={() => void startUpload()}>
              {uploading && <LoaderCircle className="animate-spin" aria-hidden />}
              {uploading
                ? `Đang tải lên (${counts.queued}/${counts.queued + counts.active + counts.ready + counts.failed})…`
                : `Tải lên ${counts.ready + counts.failed} CV hợp lệ`}
            </Button>
          </div>
        </section>
      )}
    </div>
  );
}
