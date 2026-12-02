"use client";

import { FileText, Search, UploadCloud, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { JdReport } from "@/components/match-jd/jd-report";
import { SkillGapTable } from "@/components/match-jd/skill-gap-table";
import { browserAuth, MatchErrorBox } from "@/components/match/match-results";
import type { CvOption } from "@/components/match/match-filters";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { checkCvFile, CV_ACCEPT, CV_HEAD_BYTES, formatBytes } from "@/lib/cv-file";
import { WORK_MODE_LABEL, type WorkMode } from "@/lib/jobs/filters";
import { formatDay } from "@/lib/jobs/format";
import {
  checkJdText,
  JD_MAX_CHARS,
  JD_MIN_CHARS,
  JD_TABS,
  jdHref,
  normalizeJdText,
  type JdInput,
  type JdTab,
} from "@/lib/match-jd";
import { SLOW_HINT_MS, type Simulation } from "@/lib/match-errors";
import { fetchSingleMatch, type SingleOutcome } from "@/lib/match-single-source";
import { createClient } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";

export type PickJob = { publicId: string; title: string; meta: string };

type SearchRow = { public_id: string; title: string; company: string | null; work_mode: WorkMode; valid_through: string | null };

export type FileState = { file: File; error: null } | { file: File | null; error: string } | null;

/**
 * Form 3 cách nhập JD + chọn CV (S5-H01 · wireframe_match_jd màn 1).
 * Đổi tab / tin / CV chỉ ghi lại URL bằng history.replaceState (không điều hướng) để không mất chữ đang dán.
 * Bấm Chấm: kiểm dữ liệu rồi gọi POST /match/single-jd (S5-H04), báo cáo hiện ngay dưới form;
 * lỗi dùng chung khung Thử lại của Việc phù hợp (MatchErrorBox).
 */
export function JdForm({
  initialTab,
  initialJob,
  missingJob,
  cvs,
  initialCvId,
  savedPicks,
  recentPicks,
  savedIds,
  simulate,
}: {
  initialTab: JdTab;
  initialJob: PickJob | null;
  missingJob: boolean;
  cvs: CvOption[];
  initialCvId: string;
  savedPicks: PickJob[];
  recentPicks: PickJob[];
  /** public_id các tin đã lưu, để nút Lưu trong báo cáo hiện đúng trạng thái. */
  savedIds: string[];
  /** Giả lập lỗi ở lần chấm đầu (?gia-lap=503…, S4-H03); bấm Thử lại thì chấm thật. */
  simulate: Simulation | null;
}) {
  const [tab, setTab] = useState<JdTab>(initialTab);
  const [job, setJob] = useState<PickJob | null>(initialJob);
  const [text, setText] = useState("");
  const [file, setFile] = useState<FileState>(null);
  const [cvId, setCvId] = useState(initialCvId);
  const [showErrors, setShowErrors] = useState(false);
  const [run, setRun] = useState<
    { status: "loading"; slow: boolean } | { status: "done"; outcome: SingleOutcome; cvLabel: string; attempt: number } | null
  >(null);
  const router = useRouter();
  const runCtrl = useRef<AbortController | null>(null);
  const attempts = useRef(0);
  const lastRun = useRef<{ cvId: string; input: JdInput; cvConfirmed: boolean; cvLabel: string } | null>(null);
  const cvSelect = useRef<HTMLSelectElement>(null);
  const reportRef = useRef<HTMLDivElement>(null);
  const baseId = useId();

  const cv = cvs.find((c) => c.id === cvId);
  const textCheck = checkJdText(text);
  const input: JdInput | null =
    tab === "tin"
      ? job && { kind: "job", publicId: job.publicId, title: job.title }
      : tab === "van-ban"
        ? textCheck.ok
          ? { kind: "text", text: textCheck.text }
          : null
        : file?.file && !file.error
          ? { kind: "file", file: file.file }
          : null;

  // Ghi tab, tin, CV lên URL để F5 / gửi link vẫn giữ (văn bản và file thì không).
  useEffect(() => {
    const href = jdHref({ tab, jobId: tab === "tin" ? (job?.publicId ?? null) : null, cvId });
    if (href !== window.location.pathname + window.location.search) window.history.replaceState(null, "", href);
  }, [tab, job, cvId]);

  function pickTab(next: JdTab) {
    setTab(next);
    setShowErrors(false);
    clearResult();
  }

  // Đổi JD / CV thì kết quả cũ không còn đúng: bỏ, và hủy lượt chấm đang chạy.
  function clearResult() {
    runCtrl.current?.abort();
    setRun(null);
  }

  useEffect(() => () => runCtrl.current?.abort(), []);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setShowErrors(true);
    if (!input || !cv) return;
    lastRun.current = { cvId: cv.id, input, cvConfirmed: cv.confirmed, cvLabel: `${cv.isPrimary ? "★ " : ""}${cv.label}` };
    void score();
  }

  /** Chấm với lựa chọn đã gửi gần nhất (dùng cho cả Thử lại). Quá SLOW_HINT_MS thì báo máy chủ có thể đang khởi động. */
  async function score() {
    const job = lastRun.current;
    if (!job) return;
    runCtrl.current?.abort();
    const ctrl = new AbortController();
    runCtrl.current = ctrl;
    const attempt = attempts.current++;
    setRun({ status: "loading", slow: false });
    requestAnimationFrame(() => reportRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    const slowTimer = setTimeout(() => !ctrl.signal.aborted && setRun({ status: "loading", slow: true }), SLOW_HINT_MS);
    try {
      const outcome = await fetchSingleMatch(job.cvId, job.input, {
        signal: ctrl.signal,
        cvConfirmed: job.cvConfirmed,
        simulate: attempt === 0 ? simulate : null,
        auth: browserAuth(),
      });
      if (!ctrl.signal.aborted) {
        setRun({ status: "done", outcome, cvLabel: job.cvLabel, attempt });
        // Lượt mới đã lưu (S5-H05): tải lại danh sách "10 lần chấm gần nhất" ở trang, giữ nguyên form.
        if (outcome.ok && outcome.data.request_id) router.refresh();
      }
    } catch {
      // bị hủy vì người dùng đổi lựa chọn: không hiện gì
    } finally {
      clearTimeout(slowTimer);
    }
  }

  function backToForm(focusCv: boolean) {
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (focusCv) cvSelect.current?.focus();
  }

  return (
    <div className="grid gap-6">
      <form onSubmit={submit} className="grid gap-5 lg:grid-cols-[minmax(0,1.5fr)_minmax(18rem,1fr)]" aria-label="Chọn JD và CV">
        <div className="grid content-start gap-3">
          <div role="tablist" aria-label="Cách nhập JD" className="flex flex-wrap gap-1 border-b-2 border-foreground/80">
            {JD_TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                id={`${baseId}-tab-${t.id}`}
                aria-selected={tab === t.id}
                aria-controls={`${baseId}-panel`}
                tabIndex={tab === t.id ? 0 : -1}
                onClick={() => pickTab(t.id)}
                onKeyDown={(e) => {
                  // S7-H05: mẫu tab WAI-ARIA, mũi tên / Home / End chuyển tab, chỉ tab đang chọn nằm trong thứ tự Tab.
                  const i = JD_TABS.findIndex((x) => x.id === tab);
                  const next =
                    e.key === "ArrowRight" ? (i + 1) % JD_TABS.length
                    : e.key === "ArrowLeft" ? (i - 1 + JD_TABS.length) % JD_TABS.length
                    : e.key === "Home" ? 0
                    : e.key === "End" ? JD_TABS.length - 1
                    : null;
                  if (next == null) return;
                  e.preventDefault();
                  pickTab(JD_TABS[next].id);
                  document.getElementById(`${baseId}-tab-${JD_TABS[next].id}`)?.focus();
                }}
                className={cn(
                  "-mb-0.5 rounded-t-md border border-b-0 px-3 py-1.5 text-sm",
                  tab === t.id ? "border-foreground bg-foreground font-medium text-background" : "bg-muted/50 hover:bg-muted",
                )}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div role="tabpanel" id={`${baseId}-panel`} aria-labelledby={`${baseId}-tab-${tab}`} className="grid gap-3">
            {tab === "tin" && (
              <JobPicker
                job={job}
                onPick={(j) => {
                  setJob(j);
                  clearResult();
                }}
                missingJob={missingJob && !job}
                savedPicks={savedPicks}
                recentPicks={recentPicks}
                showError={showErrors && !job}
              />
            )}
            {tab === "van-ban" && (
              <TextInput
                value={text}
                onChange={(v) => {
                  setText(v);
                  clearResult();
                }}
                error={showErrors && !textCheck.ok ? textCheck.error : null}
              />
            )}
            {tab === "tep" && (
              <FileInput
                state={file}
                onChange={(f) => {
                  setFile(f);
                  clearResult();
                }}
                showError={showErrors}
              />
            )}
          </div>
        </div>

        <div className="grid content-start gap-3 text-sm">
          <label className="grid gap-1.5">
            <span className="font-medium">CV dùng để chấm</span>
            <select
              ref={cvSelect}
              className="h-8 w-full rounded-lg border border-input bg-background px-2"
              value={cvId}
              onChange={(e) => {
                setCvId(e.target.value);
                clearResult();
              }}
            >
              {cvs.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.isPrimary ? "★ " : ""}
                  {c.label}
                  {c.confirmed ? "" : " (chưa xác nhận)"}
                </option>
              ))}
            </select>
          </label>
          <p className="text-xs text-muted-foreground">
            Mặc định CV chính (★), chỉ hiện CV đã đọc xong.
            {cv && !cv.confirmed && (
              <>
                {" "}
                CV này chưa xác nhận hồ sơ kỹ năng:{" "}
                <Link href={`/ho-so/${cv.id}/xac-nhan`} className="text-primary underline-offset-2 hover:underline">
                  Xác nhận hồ sơ
                </Link>{" "}
                để điểm sát hơn.
              </>
            )}
          </p>
          <div className="grid gap-1">
            <Button type="submit" className="h-9 w-fit" disabled={(showErrors && !input) || run?.status === "loading"}>
              {run?.status === "loading" ? "Đang chấm…" : "Chấm độ khớp"}
            </Button>
            {!input && <p className="text-xs text-muted-foreground">{missingHint(tab)}</p>}
          </div>
          {tab !== "tin" && (
            <p className="rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100">
              JD bạn dán hoặc tải lên chỉ dùng để chấm và lưu vào lịch sử của bạn, không đăng lên trang Việc làm.
            </p>
          )}
        </div>
      </form>

      <div ref={reportRef} className="scroll-mt-4">
        {run?.status === "loading" && <ReportLoading slow={run.slow} />}
        {run?.status === "done" &&
          (run.outcome.ok ? (
            <div className="grid gap-4">
              <JdReport
                permalink={run.outcome.data.request_id ? `/cham-do-khop/${run.outcome.data.request_id}` : undefined}
                data={run.outcome.data}
                sample={run.outcome.source === "mock"}
                elapsedMs={run.outcome.elapsedMs}
                cvLabel={run.cvLabel}
                saved={run.outcome.data.job.public_id != null && savedIds.includes(run.outcome.data.job.public_id)}
                onOtherCv={() => backToForm(true)}
                onOtherJd={() => {
                  clearResult();
                  if (tab === "tin") setJob(null);
                  backToForm(false);
                }}
              />
              <SkillGapTable gap={run.outcome.data.gap} cvId={run.outcome.data.cv_id} />
            </div>
          ) : (
            <MatchErrorBox key={run.attempt} error={run.outcome.error} onRetry={() => void score()} />
          ))}
      </div>
    </div>
  );
}

/** Đang chấm: các bước như wireframe màn 4; quá 5 giây báo máy chủ có thể đang khởi động. */
function ReportLoading({ slow }: { slow: boolean }) {
  return (
    <div aria-busy="true" className="grid gap-3 rounded-lg border p-4">
      <p role="status" className="text-sm text-muted-foreground">
        Đang chấm: đọc JD → trích kỹ năng → chấm điểm → so kỹ năng…
        {slow && (
          <b className="block font-medium text-foreground">
            Lâu hơn bình thường: máy chủ có thể đang khởi động, hoặc JD lạ cần đọc kỹ hơn. Lần đầu có thể mất tới 1 phút.
          </b>
        )}
      </p>
      <div className="grid gap-4 md:grid-cols-[7rem_minmax(0,1fr)]">
        <div className="h-16 animate-pulse rounded bg-muted" />
        <div className="grid gap-2">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-3 animate-pulse rounded bg-muted" style={{ width: `${90 - i * 12}%` }} />
          ))}
        </div>
      </div>
    </div>
  );
}

function missingHint(tab: JdTab): string {
  if (tab === "tin") return "Chọn một tin để chấm.";
  if (tab === "van-ban") return `Dán nội dung JD, tối thiểu ${JD_MIN_CHARS} ký tự.`;
  return "Chọn file JD (PDF hoặc DOCX, tối đa 5 MB).";
}

/** Tab 1: tin đã chọn, ô tìm tin đang mở (api.search_jobs), gợi ý nhanh từ Việc đã lưu và lần Top N gần nhất. */
function JobPicker({
  job,
  onPick,
  missingJob,
  savedPicks,
  recentPicks,
  showError,
}: {
  job: PickJob | null;
  onPick: (j: PickJob | null) => void;
  missingJob: boolean;
  savedPicks: PickJob[];
  recentPicks: PickJob[];
  showError: boolean;
}) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<SearchRow[] | null>(null);
  const [searchError, setSearchError] = useState(false);
  const q = query.trim();

  useEffect(() => {
    if (q.length < 2) return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      const { data, error } = await createClient()
        .schema("api")
        .rpc("search_jobs", { q, page: 1, page_size: 8 });
      if (cancelled) return;
      setSearchError(!!error);
      setRows(error ? [] : ((data ?? []) as SearchRow[]));
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [q]);

  if (job) {
    return (
      <div className="grid gap-1 rounded-lg border p-3">
        <span className="text-xs text-muted-foreground">Đã chọn</span>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Link href={`/viec-lam/${job.publicId}`} className="font-medium hover:underline">
            {job.title}
          </Link>
          {job.meta && <span className="text-sm text-muted-foreground">{job.meta}</span>}
          <Button type="button" variant="outline" size="sm" className="ml-auto" onClick={() => onPick(null)}>
            Đổi tin
          </Button>
        </div>
      </div>
    );
  }

  const results = q.length >= 2 ? rows : null;
  return (
    <div className="grid gap-3">
      {missingJob && (
        <p className="rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100">
          Tin trong đường dẫn đã đóng hoặc không còn. Hãy chọn tin khác, hoặc dán nội dung JD ở tab 2 để chấm.
        </p>
      )}
      <label className="relative grid">
        <span className="sr-only">Tìm tin đang mở</span>
        <Search className="pointer-events-none absolute top-2 left-2.5 size-4 text-muted-foreground" aria-hidden />
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Tìm theo chức danh, công ty, kỹ năng… (chỉ tin đang mở)"
          className="h-8 pl-8"
          aria-invalid={showError || undefined}
        />
      </label>
      {showError && <p className="text-sm text-destructive">Chọn một tin để chấm.</p>}

      {results ? (
        <ul className="grid divide-y rounded-lg border text-sm" aria-label="Kết quả tìm tin">
          {results.length === 0 ? (
            <li className="p-3 text-muted-foreground">
              {searchError ? "Chưa tìm được, hãy thử lại." : "Không thấy tin đang mở nào. Thử từ khóa khác hoặc dán JD ở tab 2."}
            </li>
          ) : (
            results.map((r) => {
              const meta = [
                r.company,
                r.work_mode !== "unknown" ? WORK_MODE_LABEL[r.work_mode] : null,
                r.valid_through ? `hạn ${formatDay(r.valid_through)}` : null,
              ]
                .filter(Boolean)
                .join(" · ");
              return (
                <li key={r.public_id}>
                  <button
                    type="button"
                    onClick={() => onPick({ publicId: r.public_id, title: r.title, meta })}
                    className="grid w-full gap-0.5 p-2.5 text-left hover:bg-muted"
                  >
                    <span className="font-medium">{r.title}</span>
                    <span className="text-xs text-muted-foreground">{meta}</span>
                  </button>
                </li>
              );
            })
          )}
        </ul>
      ) : q.length > 0 ? (
        <p role="status" className="text-xs text-muted-foreground">
          {q.length >= 2 ? "Đang tìm…" : "Gõ ít nhất 2 ký tự để tìm."}
        </p>
      ) : null}

      <QuickPicks title="Việc đã lưu" picks={savedPicks} onPick={onPick} />
      <QuickPicks title="Top N lần gần nhất" picks={recentPicks} onPick={onPick} />
      {savedPicks.length === 0 && recentPicks.length === 0 && !results && (
        <p className="text-xs text-muted-foreground">
          Mẹo: bấm &quot;Chấm độ khớp với CV&quot; ở trang chi tiết tin để mở trang này với tin đó đã chọn sẵn.
        </p>
      )}
    </div>
  );
}

function QuickPicks({ title, picks, onPick }: { title: string; picks: PickJob[]; onPick: (j: PickJob) => void }) {
  if (picks.length === 0) return null;
  return (
    <div className="grid gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">{title}</span>
      <div className="flex flex-wrap gap-1.5">
        {picks.map((p) => (
          <button
            key={p.publicId}
            type="button"
            title={p.meta}
            onClick={() => onPick(p)}
            className="max-w-72 truncate rounded-full border px-2.5 py-0.5 text-xs hover:bg-muted"
          >
            {p.title}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Tab 2: ô dán JD, đếm ký tự sau khi gọn khoảng trắng (đúng như sẽ gửi). */
export function TextInput({ value, onChange, error }: { value: string; onChange: (v: string) => void; error: string | null }) {
  const id = useId();
  const count = normalizeJdText(value).length;
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        Nội dung JD
      </label>
      <textarea
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        rows={12}
        placeholder="Dán toàn bộ mô tả công việc, yêu cầu, quyền lợi… Không cần dán thông tin liên hệ."
        aria-invalid={error ? true : undefined}
        aria-describedby={`${id}-hint`}
        className="w-full rounded-lg border border-input bg-background p-2.5 text-sm leading-relaxed"
      />
      <p id={`${id}-hint`} className={cn("text-xs", count > JD_MAX_CHARS ? "text-destructive" : "text-muted-foreground")}>
        {count.toLocaleString("vi-VN")} / {JD_MAX_CHARS.toLocaleString("vi-VN")} ký tự · tối thiểu {JD_MIN_CHARS}
      </p>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

/** Tab 3: chọn / kéo thả file JD. Dùng chung luật với tải CV (PDF, DOCX ≤ 5 MB, kiểm byte đầu tệp). */
export function FileInput({
  state,
  onChange,
  showError,
}: {
  state: FileState;
  onChange: (s: FileState) => void;
  showError: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  async function take(file: File | undefined) {
    if (!file) return;
    const head = new Uint8Array(await file.slice(0, CV_HEAD_BYTES).arrayBuffer());
    const check = checkCvFile(file, head);
    onChange(check.ok ? { file, error: null } : { file: null, error: check.error });
  }

  return (
    <div className="grid gap-2">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void take(e.dataTransfer.files[0]);
        }}
        className={cn(
          "grid justify-items-center gap-2 rounded-lg border-2 border-dashed p-8 text-center text-sm",
          over && "border-primary bg-primary/5",
        )}
      >
        <UploadCloud className="size-7 text-muted-foreground" aria-hidden />
        <p>Kéo thả file JD vào đây, hoặc</p>
        <Button type="button" variant="outline" size="sm" onClick={() => inputRef.current?.click()}>
          Chọn file
        </Button>
        <p className="text-xs text-muted-foreground">PDF hoặc DOCX, tối đa 5 MB. File ảnh scan sẽ không đọc được chữ.</p>
        <input
          ref={inputRef}
          type="file"
          accept={CV_ACCEPT}
          className="sr-only"
          aria-label="Chọn file JD"
          tabIndex={-1} // nút "Chọn file" đã mở ô này: không để thêm một điểm dừng Tab vô hình (S7-H05)
          onChange={(e) => {
            void take(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </div>
      {state?.file && !state.error && (
        <div className="flex items-center gap-2 rounded-lg border p-2.5 text-sm">
          <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          <span className="min-w-0 truncate font-medium">{state.file.name}</span>
          <span className="text-xs text-muted-foreground">{formatBytes(state.file.size)}</span>
          <Button type="button" variant="ghost" size="icon-sm" className="ml-auto" aria-label="Bỏ file" onClick={() => onChange(null)}>
            <X aria-hidden />
          </Button>
        </div>
      )}
      {state?.error && (
        <p role="alert" className="text-sm text-destructive">
          {state.error}
        </p>
      )}
      {showError && !state && <p className="text-sm text-destructive">Chọn file JD (PDF hoặc DOCX).</p>}
    </div>
  );
}
