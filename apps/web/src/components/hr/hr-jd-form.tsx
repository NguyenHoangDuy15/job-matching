"use client";

import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  LoaderCircle,
  Plus,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { saveHrJobAction } from "@/app/actions/hr";
import { FileInput, TextInput, type FileState } from "@/components/match-jd/jd-form";
import { browserAuth, MatchErrorBox } from "@/components/match/match-results";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { searchSkills, type TaxonomySkill } from "@/lib/cv-profile";
import {
  HR_WORK_MODES,
  HR_WORK_MODE_LABEL,
  JOB_FAMILIES,
  MAX_JOB_TITLE,
  SENIORITIES,
  SENIORITY_LABEL,
  addSkill,
  formFromParse,
  hasFormChanges,
  isAiSuggested,
  isLowConfidence,
  parseJd,
  removeSkill,
  splitHighlight,
  suggestions,
  toggleSkillLevel,
  validateJdForm,
  type FormSkill,
  type JdFormValues,
  type JdParseInput,
  type JdParseWarning,
  type SaveJobAction,
  type SkillLevel,
} from "@/lib/hr/jd-parse";
import { JOB_STATUS_CLASS, JOB_STATUS_LABEL, type JobUiStatus } from "@/lib/hr/my-jobs";
import { SLOW_HINT_MS, type MatchError } from "@/lib/match-errors";
import { checkJdText } from "@/lib/match-jd";
import { cn } from "@/lib/utils";

// S5-T05 · US-23: HR tạo / sửa JD: dán hoặc tải file → gọi POST /jd/parse → chỉnh kỹ năng bắt buộc / ưu tiên → lưu.

type ParseTab = "van-ban" | "tep";

type ParseRunState =
  | null
  | { status: "loading"; slow: boolean }
  | { status: "error"; error: MatchError; attempt: number }
  | {
      status: "done";
      warnings: JdParseWarning[];
      mentioned: { skill_id: string; name: string }[];
      elapsedMs: number;
      skillCount: number;
      requiredCount: number;
      preferredCount: number;
      filename: string | null;
    };

const LEAVE_PROMPT = "Bạn có thay đổi chưa lưu. Rời khỏi trang này?";

const SELECT_CLASS =
  "h-9 w-full rounded-lg border border-input bg-background px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

const TEXTAREA_CLASS =
  "w-full min-w-0 rounded-lg border border-input bg-background p-2.5 text-sm leading-relaxed outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

function savedMessage(action: SaveJobAction, skillsCount?: number): string {
  const skillsPart = skillsCount != null ? ` (${skillsCount} kỹ năng)` : "";
  if (action === "draft") return `Đã lưu nháp JD${skillsPart}.`;
  if (action === "publish") return `Đã lưu và đăng tuyển JD${skillsPart}.`;
  return `Đã lưu và đóng tin tuyển dụng${skillsPart}.`;
}

export function HrJdForm({
  jobId,
  initialValues,
  initialStatus,
  taxonomy,
  justSavedAction = null,
}: {
  jobId: number | null;
  initialValues: JdFormValues;
  initialStatus: JobUiStatus | null;
  taxonomy: TaxonomySkill[];
  /** Hiện banner sau khi tạo mới và chuyển sang URL sửa (?da-luu=draft|publish). */
  justSavedAction?: SaveJobAction | null;
}) {
  const router = useRouter();
  const baseId = useId();
  const skillsRef = useRef<HTMLElement>(null);
  const titleRef = useRef<HTMLInputElement>(null);
  const yearsRef = useRef<HTMLInputElement>(null);
  const parseCtrl = useRef<AbortController | null>(null);
  const parseAttempts = useRef(0);
  const lastParseInput = useRef<JdParseInput | null>(null);

  const [savedSnapshot, setSavedSnapshot] = useState<JdFormValues>(initialValues);
  const [form, setForm] = useState<JdFormValues>(initialValues);
  const [status, setStatus] = useState<JobUiStatus | null>(initialStatus);

  const [parseOpen, setParseOpen] = useState(jobId === null);
  const [parseTab, setParseTab] = useState<ParseTab>("van-ban");
  const [rawText, setRawText] = useState("");
  const [file, setFile] = useState<FileState>(null);
  const [showParseErrors, setShowParseErrors] = useState(false);
  const [parseRun, setParseRun] = useState<ParseRunState>(null);

  const [savingAction, setSavingAction] = useState<SaveJobAction | null>(null);
  const [saveError, setSaveError] = useState<{ message: string; field?: "title" | "years_exp_min" } | null>(null);
  const [saveNotice, setSaveNotice] = useState<string | null>(() =>
    justSavedAction ? savedMessage(justSavedAction) : null,
  );

  const dirty = hasFormChanges(savedSnapshot, form);

  useEffect(() => () => parseCtrl.current?.abort(), []);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const textCheck = checkJdText(rawText);
  const parseInput: JdParseInput | null =
    parseTab === "van-ban"
      ? textCheck.ok
        ? { kind: "text", text: textCheck.text }
        : null
      : file?.file && !file.error
        ? { kind: "file", file: file.file }
        : null;

  function patchForm(patch: Partial<JdFormValues>) {
    setForm((prev) => ({ ...prev, ...patch }));
    setSaveError(null);
    setSaveNotice(null);
  }

  function submitParse() {
    setShowParseErrors(true);
    if (!parseInput) return;
    lastParseInput.current = parseInput;
    void runParse();
  }

  async function runParse() {
    const input = lastParseInput.current;
    if (!input) return;
    parseCtrl.current?.abort();
    const ctrl = new AbortController();
    parseCtrl.current = ctrl;
    const attempt = parseAttempts.current++;
    const started = performance.now();
    setParseRun({ status: "loading", slow: false });
    const slowTimer = setTimeout(
      () => !ctrl.signal.aborted && setParseRun({ status: "loading", slow: true }),
      SLOW_HINT_MS,
    );
    try {
      const outcome = await parseJd(input, { auth: browserAuth(), signal: ctrl.signal });
      if (ctrl.signal.aborted) return;
      if (!outcome.ok) {
        setParseRun({ status: "error", error: outcome.error, attempt });
        return;
      }
      const data = outcome.data;
      const next = formFromParse(data, form);
      setForm(next);
      setSaveError(null);
      setSaveNotice(null);
      const reqCount = next.skills.filter((s) => s.level === "required").length;
      const prefCount = next.skills.length - reqCount;
      setParseRun({
        status: "done",
        warnings: data.warnings,
        mentioned: data.mentioned,
        elapsedMs: Math.round(performance.now() - started),
        skillCount: next.skills.length,
        requiredCount: reqCount,
        preferredCount: prefCount,
        filename: data.filename,
      });
      requestAnimationFrame(() => skillsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch {
      // bị hủy khi rời trang hoặc chạy phân tích mới
    } finally {
      clearTimeout(slowTimer);
    }
  }

  async function handleSave(action: SaveJobAction) {
    const checked = validateJdForm(form, action, jobId);
    if (!checked.ok) {
      setSaveError({ message: checked.error, field: checked.field });
      setSaveNotice(null);
      if (checked.field === "title") titleRef.current?.focus();
      if (checked.field === "years_exp_min") yearsRef.current?.focus();
      return;
    }

    setSavingAction(action);
    setSaveError(null);
    setSaveNotice(null);
    try {
      const res = await saveHrJobAction({ jobId, action, values: form });
      if (!res.ok) {
        setSaveError({ message: res.error, field: res.field });
        if (res.field === "title") titleRef.current?.focus();
        if (res.field === "years_exp_min") yearsRef.current?.focus();
        return;
      }

      setSavedSnapshot(form);
      if (jobId === null) {
        router.replace(`/hr/tin-tuyen-dung/${res.id}?da-luu=${action}`);
        return;
      }
      const nextStatus: JobUiStatus = action === "draft" ? "draft" : action === "publish" ? "open" : "closed";
      setStatus(nextStatus);
      setSaveNotice(savedMessage(action, res.skillsCount));
      router.refresh();
    } catch {
      setSaveError({ message: "Không gửi được yêu cầu lưu JD. Hãy kiểm tra mạng rồi thử lại." });
    } finally {
      setSavingAction(null);
    }
  }

  const requiredSkills = useMemo(() => form.skills.filter((s) => s.level === "required"), [form.skills]);
  const preferredSkills = useMemo(() => form.skills.filter((s) => s.level === "preferred"), [form.skills]);
  const mentionedList = useMemo(
    () => (parseRun?.status === "done" ? suggestions(parseRun.mentioned, form.skills) : []),
    [parseRun, form.skills],
  );
  const excludeIds = useMemo(() => {
    const slugs = new Set(form.skills.map((s) => s.slug));
    return new Set(taxonomy.filter((t) => slugs.has(t.slug)).map((t) => t.id));
  }, [taxonomy, form.skills]);

  const busy = savingAction !== null;

  return (
    <div className="grid gap-6">
      {/* Thanh trạng thái đầu trang */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          {status && (
            <span
              className={cn(
                "inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium",
                JOB_STATUS_CLASS[status],
              )}
            >
              {JOB_STATUS_LABEL[status]}
            </span>
          )}
          <span>
            {jobId === null
              ? "Dán hoặc tải file JD để hệ thống tự tách mục và đề xuất kỹ năng, rồi chỉnh lại trước khi lưu."
              : "Chỉnh nội dung, kỹ năng bắt buộc / ưu tiên hoặc trạng thái tin tuyển dụng."}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {jobId !== null && (
            <Link
              href={`/hr/tin-tuyen-dung/${jobId}/tai-cv`}
              className={buttonVariants({ size: "sm" })}
              onClick={(e) => {
                if (dirty && !window.confirm(LEAVE_PROMPT)) e.preventDefault();
              }}
            >
              Tải lô CV
            </Link>
          )}
          <Link
            href="/hr/tin-tuyen-dung"
            className={buttonVariants({ variant: "outline", size: "sm" })}
            onClick={(e) => {
              if (dirty && !window.confirm(LEAVE_PROMPT)) e.preventDefault();
            }}
          >
            ← Danh sách tin tuyển dụng
          </Link>
        </div>
      </div>

      {/* Bước 1: Dán hoặc tải file JD → gọi /jd/parse */}
      <section aria-labelledby={`${baseId}-parse-heading`} className="grid gap-4 rounded-lg border p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="grid gap-0.5">
            <h2 id={`${baseId}-parse-heading`} className="flex items-center gap-2 font-semibold">
              <Sparkles className="size-4 text-primary" aria-hidden />
              Phân tích JD tự động
            </h2>
            <p className="text-xs text-muted-foreground">
              Gọi API tách mục và trích kỹ năng bắt buộc / ưu tiên. Các ô bạn đã tự nhập sẽ được giữ nguyên.
            </p>
          </div>
          {jobId !== null && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-expanded={parseOpen}
              onClick={() => setParseOpen((v) => !v)}
            >
              {parseOpen ? (
                <>
                  Thu gọn <ChevronUp className="size-4" aria-hidden />
                </>
              ) : (
                <>
                  Phân tích từ JD mới <ChevronDown className="size-4" aria-hidden />
                </>
              )}
            </Button>
          )}
        </div>

        {parseOpen && (
          <div className="grid gap-4">
            <div role="tablist" aria-label="Cách nhập JD để phân tích" className="flex flex-wrap gap-1 border-b-2 border-foreground/80">
              {(
                [
                  { id: "van-ban", label: "Dán JD" },
                  { id: "tep", label: "Tải file JD" },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  id={`${baseId}-tab-${t.id}`}
                  aria-selected={parseTab === t.id}
                  aria-controls={`${baseId}-parse-panel`}
                  onClick={() => {
                    setParseTab(t.id);
                    setShowParseErrors(false);
                  }}
                  className={cn(
                    "-mb-0.5 rounded-t-md border border-b-0 px-3 py-1.5 text-sm",
                    parseTab === t.id
                      ? "border-foreground bg-foreground font-medium text-background"
                      : "bg-muted/50 hover:bg-muted",
                  )}
                >
                  {t.label}
                </button>
              ))}
            </div>

            <div
              role="tabpanel"
              id={`${baseId}-parse-panel`}
              aria-labelledby={`${baseId}-tab-${parseTab}`}
              className="grid gap-3"
            >
              {parseTab === "van-ban" ? (
                <TextInput
                  value={rawText}
                  onChange={setRawText}
                  error={showParseErrors && !textCheck.ok ? textCheck.error : null}
                />
              ) : (
                <FileInput state={file} onChange={setFile} showError={showParseErrors} />
              )}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <Button
                type="button"
                onClick={submitParse}
                disabled={parseRun?.status === "loading" || busy}
              >
                {parseRun?.status === "loading" && <LoaderCircle className="animate-spin" aria-hidden />}
                {parseRun?.status === "loading" ? "Đang phân tích…" : "Phân tích JD"}
              </Button>
              {!parseInput && (
                <span className="text-xs text-muted-foreground">
                  {parseTab === "van-ban"
                    ? "Dán tối thiểu 200 ký tự để hệ thống đọc đủ yêu cầu."
                    : "Chọn file PDF hoặc DOCX tối đa 5 MB."}
                </span>
              )}
            </div>

            {parseRun?.status === "loading" && (
              <div aria-busy="true" className="grid gap-2 rounded-lg border bg-muted/30 p-3 text-sm text-muted-foreground">
                <p role="status">Đang phân tích: đọc JD → tách mục → trích kỹ năng bắt buộc / ưu tiên…</p>
                {parseRun.slow && (
                  <p className="font-medium text-foreground">
                    Lâu hơn bình thường: máy chủ có thể đang khởi động. Lần đầu có thể mất tới 45 giây.
                  </p>
                )}
              </div>
            )}

            {parseRun?.status === "error" && (
              <MatchErrorBox key={parseRun.attempt} error={parseRun.error} onRetry={() => void runParse()} />
            )}

            {parseRun?.status === "done" && (
              <Alert>
                <CheckCircle2 aria-hidden />
                <AlertTitle>
                  Đã phân tích xong{parseRun.filename ? ` (${parseRun.filename})` : ""} trong{" "}
                  {(parseRun.elapsedMs / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} giây
                </AlertTitle>
                <AlertDescription>
                  Trích được {parseRun.skillCount} kỹ năng ({parseRun.requiredCount} bắt buộc,{" "}
                  {parseRun.preferredCount} ưu tiên) và điền sẵn các mục bên dưới. Hãy kiểm tra và chỉnh lại trước khi lưu.
                </AlertDescription>
              </Alert>
            )}
          </div>
        )}
      </section>

      {/* Bước 2: Chỉnh kỹ năng Bắt buộc / Ưu tiên */}
      <section ref={skillsRef} aria-labelledby={`${baseId}-skills-heading`} className="scroll-mt-4 grid gap-4 rounded-lg border p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex flex-wrap items-baseline gap-x-2">
            <h2 id={`${baseId}-skills-heading`} className="font-semibold">
              Kỹ năng yêu cầu
            </h2>
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium tabular-nums">
              {form.skills.length}
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            Bấm mũi tên để đổi giữa Bắt buộc và Ưu tiên. Kỹ năng có viền nét đứt có độ tin cậy thấp, cần xem lại.
          </p>
        </div>

        {parseRun?.status === "done" && parseRun.warnings.length > 0 && (
          <div className="grid gap-1.5 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100">
            <p className="flex items-center gap-1.5 font-medium">
              <AlertTriangle className="size-4 shrink-0" aria-hidden />
              Lưu ý từ bộ phân tích JD
            </p>
            <ul className="list-disc space-y-0.5 pl-5 text-xs">
              {parseRun.warnings.map((w, i) => (
                <li key={`${w.code}-${i}`}>{w.message_vi}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="grid gap-4 md:grid-cols-2">
          <SkillColumn
            title="Bắt buộc"
            hint="Ứng viên cần có các kỹ năng này"
            level="required"
            skills={requiredSkills}
            emptyText="Chưa có kỹ năng bắt buộc. Phân tích JD hoặc thêm từ từ điển bên dưới."
            onToggle={(slug) => patchForm({ skills: toggleSkillLevel(form.skills, slug) })}
            onRemove={(slug) => patchForm({ skills: removeSkill(form.skills, slug) })}
          />
          <SkillColumn
            title="Ưu tiên"
            hint="Có là lợi thế, không bắt buộc"
            level="preferred"
            skills={preferredSkills}
            emptyText="Chưa có kỹ năng ưu tiên."
            onToggle={(slug) => patchForm({ skills: toggleSkillLevel(form.skills, slug) })}
            onRemove={(slug) => patchForm({ skills: removeSkill(form.skills, slug) })}
          />
        </div>

        {mentionedList.length > 0 && (
          <div className="grid gap-2 rounded-lg border border-dashed p-3">
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-sm font-medium">Có nhắc trong mô tả — Thêm?</span>
              <span className="text-xs text-muted-foreground">
                Kỹ năng xuất hiện trong phần mô tả nhưng không nằm ở mục Yêu cầu / Ưu tiên.
              </span>
            </div>
            <ul className="flex flex-wrap gap-2">
              {mentionedList.map((m) => (
                <li key={m.skill_id} className="flex items-center gap-1 rounded-full border bg-background py-0.5 pr-1 pl-2.5 text-xs">
                  <span className="font-medium">{m.name}</span>
                  <button
                    type="button"
                    className="rounded-full bg-primary/10 px-2 py-0.5 text-primary hover:bg-primary/20"
                    onClick={() => patchForm({ skills: addSkill(form.skills, { slug: m.skill_id, name: m.name }, "required") })}
                  >
                    + Bắt buộc
                  </button>
                  <button
                    type="button"
                    className="rounded-full bg-muted px-2 py-0.5 text-muted-foreground hover:bg-muted/80 hover:text-foreground"
                    onClick={() => patchForm({ skills: addSkill(form.skills, { slug: m.skill_id, name: m.name }, "preferred") })}
                  >
                    + Ưu tiên
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        <HrSkillPicker
          taxonomy={taxonomy}
          excludeIds={excludeIds}
          onPick={(skill, level) => patchForm({ skills: addSkill(form.skills, { slug: skill.slug, name: skill.name }, level) })}
        />
      </section>

      {/* Bước 3: Thông tin chung và nội dung JD */}
      <section aria-labelledby={`${baseId}-info-heading`} className="grid gap-4 rounded-lg border p-4">
        <h2 id={`${baseId}-info-heading`} className="font-semibold">
          Thông tin tin tuyển dụng
        </h2>

        <div className="grid gap-1.5">
          <label htmlFor={`${baseId}-title`} className="text-sm font-medium">
            Tiêu đề vị trí <span className="text-destructive">*</span>
          </label>
          <Input
            ref={titleRef}
            id={`${baseId}-title`}
            value={form.title}
            maxLength={MAX_JOB_TITLE}
            placeholder="Ví dụ: Backend Developer (Java / Spring Boot)"
            onChange={(e) => patchForm({ title: e.target.value })}
            aria-invalid={saveError?.field === "title" || undefined}
          />
          {saveError?.field === "title" && <p className="text-xs text-destructive">{saveError.message}</p>}
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="grid content-start gap-1.5">
            <label htmlFor={`${baseId}-family`} className="text-sm font-medium">
              Nhóm nghề
            </label>
            <select
              id={`${baseId}-family`}
              className={SELECT_CLASS}
              value={form.job_family_id}
              onChange={(e) => patchForm({ job_family_id: e.target.value })}
            >
              <option value="">— Chưa chọn —</option>
              {JOB_FAMILIES.map((f) => (
                <option key={f.id} value={String(f.id)}>
                  {f.name}
                </option>
              ))}
            </select>
          </div>

          <div className="grid content-start gap-1.5">
            <label htmlFor={`${baseId}-seniority`} className="text-sm font-medium">
              Cấp bậc
            </label>
            <select
              id={`${baseId}-seniority`}
              className={SELECT_CLASS}
              value={form.seniority}
              onChange={(e) => patchForm({ seniority: e.target.value })}
            >
              <option value="">— Chưa rõ —</option>
              {SENIORITIES.map((s) => (
                <option key={s} value={s}>
                  {SENIORITY_LABEL[s]}
                </option>
              ))}
            </select>
          </div>

          <div className="grid content-start gap-1.5">
            <label htmlFor={`${baseId}-work-mode`} className="text-sm font-medium">
              Hình thức làm việc
            </label>
            <select
              id={`${baseId}-work-mode`}
              className={SELECT_CLASS}
              value={form.work_mode}
              onChange={(e) => patchForm({ work_mode: e.target.value })}
            >
              <option value="">— Chưa rõ —</option>
              {HR_WORK_MODES.map((m) => (
                <option key={m} value={m}>
                  {HR_WORK_MODE_LABEL[m]}
                </option>
              ))}
            </select>
          </div>

          <div className="grid content-start gap-1.5">
            <label htmlFor={`${baseId}-years`} className="text-sm font-medium">
              Kinh nghiệm tối thiểu (năm)
            </label>
            <Input
              ref={yearsRef}
              id={`${baseId}-years`}
              inputMode="decimal"
              value={form.years_exp_min}
              placeholder="Ví dụ: 2"
              onChange={(e) => patchForm({ years_exp_min: e.target.value })}
              aria-invalid={saveError?.field === "years_exp_min" || undefined}
              aria-describedby={`${baseId}-years-hint`}
            />
            <p
              id={`${baseId}-years-hint`}
              className={cn("text-xs", saveError?.field === "years_exp_min" ? "text-destructive" : "text-muted-foreground")}
            >
              {saveError?.field === "years_exp_min" ? saveError.message : "0 = không yêu cầu, trống = không ghi."}
            </p>
          </div>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <SectionTextarea
            id={`${baseId}-desc`}
            label="Mô tả công việc"
            value={form.description}
            placeholder="Trách nhiệm chính, sản phẩm, quy trình làm việc…"
            onChange={(v) => patchForm({ description: v })}
          />
          <SectionTextarea
            id={`${baseId}-req`}
            label="Yêu cầu ứng viên"
            value={form.requirements}
            placeholder="Kinh nghiệm, kiến thức chuyên môn, kỹ năng bắt buộc…"
            onChange={(v) => patchForm({ requirements: v })}
          />
          <SectionTextarea
            id={`${baseId}-pref`}
            label="Ưu tiên / Điểm cộng"
            value={form.preferred}
            placeholder="Kỹ năng, chứng chỉ hoặc kinh nghiệm cộng thêm…"
            onChange={(v) => patchForm({ preferred: v })}
          />
          <SectionTextarea
            id={`${baseId}-ben`}
            label="Quyền lợi"
            value={form.benefits}
            placeholder="Thu nhập, thưởng, bảo hiểm, môi trường làm việc…"
            onChange={(v) => patchForm({ benefits: v })}
          />
        </div>
      </section>

      {/* Thông báo lưu */}
      {saveError && (
        <Alert variant="destructive">
          <XCircle aria-hidden />
          <AlertTitle>Chưa lưu được JD</AlertTitle>
          <AlertDescription>{saveError.message}</AlertDescription>
        </Alert>
      )}
      {saveNotice && (
        <Alert>
          <CheckCircle2 aria-hidden />
          <AlertTitle>{saveNotice}</AlertTitle>
          <AlertDescription>
            Bạn có thể tiếp tục chỉnh sửa hoặc{" "}
            <Link href="/hr/tin-tuyen-dung" className="font-medium underline underline-offset-4">
              xem danh sách tin tuyển dụng
            </Link>
            .
          </AlertDescription>
        </Alert>
      )}

      {/* Bước 4: Thanh lưu dính cuối trang */}
      <div className="sticky bottom-0 z-10 flex flex-wrap items-center gap-2 border-t bg-background py-3">
        <Link
          href="/hr/tin-tuyen-dung"
          className={buttonVariants({ variant: "ghost", size: "sm" })}
          onClick={(e) => {
            if (dirty && !window.confirm(LEAVE_PROMPT)) e.preventDefault();
          }}
        >
          ← Tin tuyển dụng
        </Link>

        <span className="ml-auto text-xs text-muted-foreground" aria-live="polite">
          {dirty ? "Chưa lưu thay đổi" : status ? `Trạng thái: ${JOB_STATUS_LABEL[status]}` : ""}
        </span>

        {jobId !== null && status === "open" && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => void handleSave("close")}
          >
            {savingAction === "close" && <LoaderCircle className="animate-spin" aria-hidden />}
            Đóng tin
          </Button>
        )}

        {jobId !== null && status === "closed" && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => void handleSave("close")}
          >
            {savingAction === "close" && <LoaderCircle className="animate-spin" aria-hidden />}
            Lưu thay đổi
          </Button>
        )}

        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => void handleSave("draft")}
        >
          {savingAction === "draft" && <LoaderCircle className="animate-spin" aria-hidden />}
          {status === "open" ? "Chuyển về nháp" : "Lưu nháp"}
        </Button>

        <Button type="button" size="sm" disabled={busy} onClick={() => void handleSave("publish")}>
          {savingAction === "publish" && <LoaderCircle className="animate-spin" aria-hidden />}
          {status === "open" ? "Lưu thay đổi" : status === "closed" ? "Mở tuyển lại" : "Đăng tuyển"}
        </Button>
      </div>
    </div>
  );
}

function SectionTextarea({
  id,
  label,
  value,
  placeholder,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  placeholder: string;
  onChange: (v: string) => void;
}) {
  return (
    <div className="grid content-start gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <textarea
        id={id}
        rows={6}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className={TEXTAREA_CLASS}
      />
    </div>
  );
}

function SkillColumn({
  title,
  hint,
  level,
  skills,
  emptyText,
  onToggle,
  onRemove,
}: {
  title: string;
  hint: string;
  level: SkillLevel;
  skills: FormSkill[];
  emptyText: string;
  onToggle: (slug: string) => void;
  onRemove: (slug: string) => void;
}) {
  const isReq = level === "required";
  return (
    <div className="grid content-start gap-3 rounded-lg border bg-muted/20 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex items-baseline gap-2">
          <h3 className="text-sm font-semibold">{title}</h3>
          <span
            className={cn(
              "rounded-full px-2 py-0.5 text-xs font-medium tabular-nums",
              isReq
                ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200"
                : "bg-muted text-muted-foreground",
            )}
          >
            {skills.length}
          </span>
        </div>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </div>

      {skills.length === 0 ? (
        <p className="rounded-md border border-dashed p-4 text-center text-xs text-muted-foreground">{emptyText}</p>
      ) : (
        <ul className="grid gap-2">
          {skills.map((s) => {
            const low = isLowConfidence(s);
            const ai = isAiSuggested(s);
            const parts = s.evidence ? splitHighlight(s.evidence, s.evidenceHighlight) : null;
            return (
              <li
                key={s.slug}
                className={cn(
                  "grid gap-1.5 rounded-lg border bg-background p-2.5 text-sm",
                  low && "border-dashed opacity-75",
                )}
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-medium">{s.name}</span>
                  {ai && (
                    <span
                      title="Kỹ năng do AI gợi ý thêm (Tầng 3), hãy kiểm tra trước khi lưu"
                      className="rounded bg-blue-100 px-1.5 py-0.5 text-[11px] font-medium text-blue-900 dark:bg-blue-950 dark:text-blue-200"
                    >
                      AI gợi ý
                    </span>
                  )}
                  {low && (
                    <span
                      title={`Độ tin cậy ${Math.round((s.confidence ?? 0) * 100)}%`}
                      className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-900 dark:bg-amber-950 dark:text-amber-200"
                    >
                      Độ tin cậy thấp
                    </span>
                  )}
                  <div className="ml-auto flex shrink-0 items-center gap-1">
                    <Button
                      type="button"
                      variant="ghost"
                      size="xs"
                      onClick={() => onToggle(s.slug)}
                      aria-label={isReq ? `Chuyển ${s.name} sang Ưu tiên` : `Chuyển ${s.name} sang Bắt buộc`}
                      title={isReq ? "Chuyển sang Ưu tiên" : "Chuyển sang Bắt buộc"}
                    >
                      {isReq ? (
                        <>
                          Ưu tiên <ArrowRight className="size-3" aria-hidden />
                        </>
                      ) : (
                        <>
                          <ArrowLeft className="size-3" aria-hidden /> Bắt buộc
                        </>
                      )}
                    </Button>
                    <button
                      type="button"
                      onClick={() => onRemove(s.slug)}
                      aria-label={`Xóa kỹ năng ${s.name}`}
                      className="grid size-6 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
                    >
                      <X className="size-3.5" aria-hidden />
                    </button>
                  </div>
                </div>
                {s.evidence && (
                  <q className="text-xs leading-relaxed text-muted-foreground">
                    {parts ? (
                      <>
                        {parts[0]}
                        <mark className="rounded-sm bg-amber-200/80 px-0.5 font-medium text-foreground dark:bg-amber-500/30">
                          {parts[1]}
                        </mark>
                        {parts[2]}
                      </>
                    ) : (
                      s.evidence
                    )}
                  </q>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/** Ô tìm và thêm kỹ năng từ từ điển ref.skills (api.v_skills), chọn thẳng mức Bắt buộc / Ưu tiên. */
function HrSkillPicker({
  taxonomy,
  excludeIds,
  onPick,
}: {
  taxonomy: TaxonomySkill[];
  excludeIds: ReadonlySet<number>;
  onPick: (skill: TaxonomySkill, level: SkillLevel) => void;
}) {
  const id = useId();
  const listId = `${id}-list`;
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [level, setLevel] = useState<SkillLevel>("required");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);

  const options = searchSkills(taxonomy, query, excludeIds);
  const showList = open && query.trim() !== "";

  function pick(skill: TaxonomySkill | undefined) {
    if (!skill) return;
    onPick(skill, level);
    setQuery("");
    setActive(0);
    setOpen(false);
    inputRef.current?.focus();
  }

  return (
    <div className="grid gap-1.5 border-t pt-3">
      <label htmlFor={id} className="text-sm font-medium">
        Thêm kỹ năng từ từ điển
      </label>
      <div className="relative flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
          <Input
            ref={inputRef}
            id={id}
            role="combobox"
            aria-expanded={showList}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={showList && options[active] ? `${listId}-${options[active].id}` : undefined}
            autoComplete="off"
            placeholder="Gõ tên kỹ năng, ví dụ: spring boot, kafka…"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onBlur={() => setOpen(false)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setOpen(true);
                setActive((i) => Math.min(i + 1, options.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActive((i) => Math.max(i - 1, 0));
              } else if (e.key === "Enter") {
                e.preventDefault();
                pick(options[active]);
              } else if (e.key === "Escape") {
                setOpen(false);
              }
            }}
          />
          {showList && (
            <ul
              id={listId}
              role="listbox"
              aria-label="Gợi ý kỹ năng"
              className="absolute top-full left-0 z-20 mt-1 grid max-h-64 w-full overflow-auto rounded-lg border bg-popover p-1 text-sm shadow-md"
            >
              {options.length === 0 ? (
                <li className="px-2 py-1.5 text-muted-foreground">Không có trong từ điển kỹ năng</li>
              ) : (
                options.map((o, i) => (
                  <li
                    key={o.id}
                    id={`${listId}-${o.id}`}
                    role="option"
                    aria-selected={i === active}
                    className={cn("cursor-pointer rounded-md px-2 py-1.5", i === active && "bg-muted")}
                    onMouseEnter={() => setActive(i)}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      pick(o);
                    }}
                  >
                    {o.name}
                  </li>
                ))
              )}
            </ul>
          )}
        </div>

        <select
          aria-label="Mức độ kỹ năng khi thêm"
          className="h-9 rounded-lg border border-input bg-background px-2.5 text-sm"
          value={level}
          onChange={(e) => setLevel(e.target.value === "preferred" ? "preferred" : "required")}
        >
          <option value="required">Bắt buộc</option>
          <option value="preferred">Ưu tiên</option>
        </select>

        <Button type="button" variant="outline" size="sm" onClick={() => pick(options[active])} disabled={options.length === 0}>
          <Plus aria-hidden /> Thêm
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        {taxonomy.length > 0
          ? "Tìm trong từ điển kỹ năng chuẩn của hệ thống (gõ không dấu hoặc tên gọi khác như reactjs đều được)."
          : "Chưa tải được từ điển kỹ năng (api.v_skills). Bạn vẫn có thể phân tích JD tự động."}
      </p>
    </div>
  );
}
