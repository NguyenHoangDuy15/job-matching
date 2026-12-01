import type { Metadata } from "next";
import Link from "next/link";
import { PageShell } from "@/components/home-cards";
import { SavedResult } from "@/components/match-jd/saved-result";
import { buttonVariants } from "@/components/ui/button";
import { requireAccess } from "@/lib/auth";
import { cvLabel } from "@/lib/cv-list";
import { todayVN } from "@/lib/jobs/format";
import { MATCH_JD_PATH } from "@/lib/match-jd";
import { fromSaved, parseRequestId, type SavedSingleMatch } from "@/lib/match-single-saved";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Kết quả chấm độ khớp" };

// S5-H05 · US-20 · docs/ui/wireframe_match_jd.png (màn 2, 5). Mở lại một lượt Chấm độ khớp đã lưu:
// F5, gửi link cho chính mình, bấm "Mở lại" ở lịch sử. Dữ liệu: api.get_single_match (0022, chỉ chủ lượt
// đọc được, người khác nhận null như không tồn tại), api.v_my_cvs, api.v_my_saved_jobs.

type CvRow = { id: string; mime: string; original_name: string | null; is_primary: boolean; profile_confirmed_at: string | null };

export default async function SavedMatchPage({ params }: PageProps<"/cham-do-khop/[id]">) {
  const { id: raw } = await params;
  await requireAccess(MATCH_JD_PATH);
  const id = parseRequestId(raw);
  const api = (await createClient()).schema("api");

  const [match, cvs] = await Promise.all([
    id ? api.rpc("get_single_match", { p_request_id: id }) : Promise.resolve({ data: null, error: null }),
    api.from("v_my_cvs").select("id, mime, original_name, is_primary, profile_confirmed_at").returns<CvRow[]>(),
  ]);
  const saved = (match.data as SavedSingleMatch | null) ?? null;

  if (!saved) {
    return (
      <PageShell title="Kết quả chấm độ khớp">
        <div className="grid max-w-2xl justify-items-start gap-3 rounded-lg border p-6">
          <p className="font-medium">{match.error ? "Chưa tải được kết quả, hãy thử lại." : "Không tìm thấy lượt chấm này"}</p>
          <p className="text-sm text-muted-foreground">
            {match.error
              ? "Có lỗi khi đọc dữ liệu. Tải lại trang sau ít phút."
              : "Lượt chấm có thể đã bị xóa cùng CV, hoặc đường dẫn không phải của tài khoản này."}
          </p>
          <Link href={MATCH_JD_PATH} className={buttonVariants({ size: "sm" })}>
            Về Chấm độ khớp
          </Link>
        </div>
      </PageShell>
    );
  }

  const cv = (cvs.data ?? []).find((c) => c.id === saved.cv_id);
  const label = cv ? `${cv.is_primary ? "★ " : ""}${cvLabel(cv)}` : "CV đã xóa";
  const confirmed = cv ? cv.profile_confirmed_at != null : true;

  let isSaved = false;
  if (saved.job.origin === "crawled" && saved.job.public_id) {
    const s = await api.from("v_my_saved_jobs").select("public_id").eq("public_id", saved.job.public_id).maybeSingle();
    isSaved = !s.error && s.data != null;
  }

  return (
    <PageShell title="Kết quả chấm độ khớp">
      <SavedResult
        data={fromSaved(saved, { cvConfirmed: confirmed, today: todayVN() })}
        cvLabel={label}
        cvConfirmed={confirmed}
        saved={isSaved}
        jdText={saved.job.origin === "crawled" ? null : saved.job.jd_text}
      />
    </PageShell>
  );
}
