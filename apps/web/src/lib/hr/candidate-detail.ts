// Helper thuần cho trang chi tiết ứng viên và xem CV gốc của HR (S6-T05, US-25).
// Bảng bằng chứng 3 nhóm: Thiếu / Yếu / Mạnh; trích dẫn giới hạn độ dài, đã che PII.
import type { CandidateGap, GapSkillItem, ReviewStatus } from "./hr-rank.ts";

export const EVIDENCE_MAX_CHARS = 220;

export type CandidateJdSkill = {
  slug: string;
  name: string;
  level: "required" | "preferred";
};

export type CandidateCvSkill = {
  slug: string;
  name: string;
  evidence_level: "strong" | "listed" | "user_added";
  evidence: string | null;
  years: number | string | null;
};

export type CandidateDetailPayload = {
  job: {
    id: number;
    title: string;
    years_exp_min: number | string | null;
    seniority: string | null;
    skills: CandidateJdSkill[];
  };
  candidate: {
    cv_id: string;
    batch_id: string | null;
    display_name: string;
    original_name: string | null;
    mime: string;
    size_bytes: number;
    /** Chỉ dùng ở server route /tep để tạo signed URL; KHÔNG truyền xuống Client Component. */
    storage_path?: string;
    file_available: boolean;
    target_title: string | null;
    years_exp: number | string | null;
    parse_status: string;
    keep: boolean;
    delete_after: string | null;
    created_at: string;
  };
  ranking: {
    request_id: number;
    ranked_at: string;
    engine_version: string;
    rank: number;
    score_h: number | string;
    k: number | null;
    m: number | null;
    e: number | null;
    x: number | null;
    gap: CandidateGap | null;
    explanation: string | null;
  } | null;
  cv_skills: CandidateCvSkill[];
  review: {
    status: ReviewStatus;
    note: string | null;
    updated_at: string | null;
  };
};

export type EvidenceRow = {
  skillId: string;
  name: string;
  reqLevel: "required" | "preferred";
  evidenceLevel: "strong" | "listed" | "user_added" | null;
  evidence: string | null;
  relation: string | null;
  cvSkill: string | null;
};

export type ThreeGroupEvidence = {
  missing: EvidenceRow[];
  weak: EvidenceRow[];
  strong: EvidenceRow[];
};

export const EVIDENCE_LEVEL_LABEL: Record<string, string> = {
  strong: "Có bằng chứng",
  listed: "Chỉ liệt kê",
  user_added: "Tự thêm",
};

/** Giới hạn độ dài đoạn trích dẫn để bảng gọn và dễ đọc. */
export function clipEvidence(text: string | null | undefined, max = EVIDENCE_MAX_CHARS): string | null {
  if (!text) return null;
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return null;
  if (clean.length <= max) return clean;
  return `${clean.slice(0, Math.max(1, max - 1)).trimEnd()}…`;
}

/** Route nội bộ chuyển hướng 303 sang signed URL 5 phút của file CV gốc ứng viên. */
export function hrCandidateFileHref(jobId: number, cvId: string, download = false): string {
  return `/hr/tin-tuyen-dung/${jobId}/ung-vien/${cvId}/tep${download ? "?tai=1" : ""}`;
}

/** Định dạng ngày YYYY-MM-DD của cột delete_after sang dd/MM/yyyy. */
export function formatRetentionDate(isoDate: string | null | undefined): string | null {
  if (!isoDate) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoDate.trim());
  if (!m) return null;
  return `${m[3]}/${m[2]}/${m[1]}`;
}

/** Dịch lỗi RPC api.hr_set_cv_keep (migration 0039). */
export function hrKeepErrorMessage(
  err: { code?: string | null; message?: string | null } | null | undefined,
): string {
  switch (err?.code) {
    case "42501":
      return "Bạn không có quyền thay đổi chế độ lưu trữ cho CV này.";
    case "22023":
      return "Yêu cầu giữ lại CV không hợp lệ.";
    case "P0002":
      return "Không tìm thấy CV thuộc công ty bạn.";
    case "PGRST202":
      return "Database chưa có migration 0039 (api.hr_set_cv_keep). Báo nhóm chạy migration rồi thử lại.";
    default:
      return "Chưa cập nhật được chế độ lưu trữ CV, hãy thử lại.";
  }
}

function sortRows(rows: EvidenceRow[]): EvidenceRow[] {
  return [...rows].sort((a, b) => {
    const reqCmp = (a.reqLevel === "required" ? 0 : 1) - (b.reqLevel === "required" ? 0 : 1);
    return reqCmp || a.name.localeCompare(b.name, "vi");
  });
}

function fromGapItem(g: GapSkillItem, cvMap: Map<string, CandidateCvSkill>): EvidenceRow {
  const cv = cvMap.get(g.cv_skill ?? g.skill_id) ?? cvMap.get(g.skill_id);
  const rawLevel = g.evidence_level ?? cv?.evidence_level ?? null;
  const evidenceLevel =
    rawLevel === "strong" || rawLevel === "listed" || rawLevel === "user_added" ? rawLevel : null;
  return {
    skillId: g.skill_id,
    name: g.name || g.skill_id,
    reqLevel: g.level === "required" ? "required" : "preferred",
    evidenceLevel,
    evidence: clipEvidence(g.evidence ?? cv?.evidence),
    relation: g.relation ?? null,
    cvSkill: g.cv_skill ?? null,
  };
}

/**
 * Dựng bảng 3 nhóm (Thiếu / Yếu / Mạnh) từ `match_results.gap` và đối chiếu `cv_skills`.
 * Nếu `gap` chưa có (hoặc rỗng khi JD vẫn có kỹ năng), tự đối chiếu trực tiếp `jdSkills` × `cvSkills`.
 */
export function buildCandidateEvidenceGroups(
  gap: CandidateGap | null | undefined,
  jdSkills: readonly CandidateJdSkill[],
  cvSkills: readonly CandidateCvSkill[],
): ThreeGroupEvidence {
  const cvMap = new Map(cvSkills.map((s) => [s.slug, s]));
  const hasGap =
    gap != null &&
    ((gap.missing?.length ?? 0) > 0 || (gap.weak?.length ?? 0) > 0 || (gap.strong?.length ?? 0) > 0);

  if (hasGap) {
    return {
      missing: sortRows((gap.missing ?? []).map((g) => fromGapItem(g, cvMap))),
      weak: sortRows((gap.weak ?? []).map((g) => fromGapItem(g, cvMap))),
      strong: sortRows((gap.strong ?? []).map((g) => fromGapItem(g, cvMap))),
    };
  }

  const missing: EvidenceRow[] = [];
  const weak: EvidenceRow[] = [];
  const strong: EvidenceRow[] = [];

  for (const jd of jdSkills) {
    const cv = cvMap.get(jd.slug);
    if (!cv) {
      missing.push({
        skillId: jd.slug,
        name: jd.name,
        reqLevel: jd.level,
        evidenceLevel: null,
        evidence: null,
        relation: null,
        cvSkill: null,
      });
    } else if (cv.evidence_level === "strong") {
      strong.push({
        skillId: jd.slug,
        name: jd.name,
        reqLevel: jd.level,
        evidenceLevel: "strong",
        evidence: clipEvidence(cv.evidence),
        relation: "exact",
        cvSkill: cv.slug,
      });
    } else {
      weak.push({
        skillId: jd.slug,
        name: jd.name,
        reqLevel: jd.level,
        evidenceLevel: cv.evidence_level,
        evidence: clipEvidence(cv.evidence),
        relation: "exact",
        cvSkill: cv.slug,
      });
    }
  }

  return {
    missing: sortRows(missing),
    weak: sortRows(weak),
    strong: sortRows(strong),
  };
}
