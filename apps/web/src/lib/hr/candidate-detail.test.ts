import { test } from "node:test";
import assert from "node:assert/strict";
import {
  buildCandidateEvidenceGroups,
  clipEvidence,
  formatRetentionDate,
  hrCandidateFileHref,
  hrKeepErrorMessage,
} from "./candidate-detail.ts";

test("clipEvidence: chuẩn hóa khoảng trắng và cắt gọn khi vượt giới hạn độ dài", () => {
  assert.equal(clipEvidence("   "), null);
  assert.equal(clipEvidence("  3 năm   Python  ", 50), "3 năm Python");
  const clipped = clipEvidence("A".repeat(300), 20);
  assert.ok(clipped && clipped.length <= 20 && clipped.endsWith("…"));
});

test("buildCandidateEvidenceGroups: đọc đủ 3 nhóm từ gap và sắp bắt buộc lên trước", () => {
  const groups = buildCandidateEvidenceGroups(
    {
      missing: [
        { skill_id: "aws", name: "AWS", level: "preferred" },
        { skill_id: "kafka", name: "Kafka", level: "required" },
      ],
      weak: [{ skill_id: "docker", name: "Docker", level: "preferred", evidence_level: "listed" }],
      strong: [
        {
          skill_id: "python",
          name: "Python",
          level: "required",
          evidence_level: "strong",
          evidence: "4 năm phát triển backend Python",
          relation: "exact",
        },
      ],
    },
    [],
    [],
  );

  assert.deepEqual(
    groups.missing.map((r) => r.skillId),
    ["kafka", "aws"],
  );
  assert.equal(groups.weak.length, 1);
  assert.equal(groups.strong[0].evidence, "4 năm phát triển backend Python");
});

test("buildCandidateEvidenceGroups: tự đối chiếu jdSkills × cvSkills khi chưa có gap", () => {
  const groups = buildCandidateEvidenceGroups(
    null,
    [
      { slug: "python", name: "Python", level: "required" },
      { slug: "sql", name: "SQL", level: "required" },
      { slug: "docker", name: "Docker", level: "preferred" },
    ],
    [
      { slug: "python", name: "Python", evidence_level: "strong", evidence: "Xây dựng ETL bằng Python", years: 3 },
      { slug: "docker", name: "Docker", evidence_level: "listed", evidence: null, years: null },
    ],
  );
  assert.deepEqual(groups.missing.map((r) => r.skillId), ["sql"]);
  assert.deepEqual(groups.weak.map((r) => r.skillId), ["docker"]);
  assert.deepEqual(groups.strong.map((r) => r.skillId), ["python"]);
});

test("hrCandidateFileHref: dựng đúng đường dẫn xem và tải CV gốc", () => {
  assert.equal(
    hrCandidateFileHref(3, "c1000000-0000-0000-0000-000000000001"),
    "/hr/tin-tuyen-dung/3/ung-vien/c1000000-0000-0000-0000-000000000001/tep",
  );
  assert.equal(
    hrCandidateFileHref(3, "c1000000-0000-0000-0000-000000000001", true),
    "/hr/tin-tuyen-dung/3/ung-vien/c1000000-0000-0000-0000-000000000001/tep?tai=1",
  );
});

test("formatRetentionDate và hrKeepErrorMessage: định dạng ngày tự xóa và dịch lỗi 0039", () => {
  assert.equal(formatRetentionDate("2026-12-31"), "31/12/2026");
  assert.equal(formatRetentionDate("2027-01-05T00:00:00Z"), "05/01/2027");
  assert.equal(formatRetentionDate(null), null);
  assert.equal(formatRetentionDate("invalid"), null);

  assert.match(hrKeepErrorMessage({ code: "42501" }), /quyền/);
  assert.match(hrKeepErrorMessage({ code: "P0002" }), /Không tìm thấy/);
  assert.match(hrKeepErrorMessage({ code: "PGRST202" }), /0039/);
});
