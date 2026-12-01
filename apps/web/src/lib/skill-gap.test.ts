// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { mockSingleMatch } from "./match-single-mock.ts";
import {
  cvFallback,
  gapCounts,
  gapGroups,
  highlightParts,
  nextStep,
  sectionLabel,
  shareText,
  weakReason,
  type SkillGap,
} from "./skill-gap.ts";

const m = (skill: string, level: "required" | "preferred", extra: Record<string, unknown> = {}) => ({
  skill_id: skill.toLowerCase(),
  skill,
  level,
  via: null,
  relation: "exact" as const,
  evidence: "strong" as const,
  ...extra,
});

const gap: SkillGap = {
  missing: [
    { skill_id: "k8s", skill: "Kubernetes", level: "preferred", market_share: 0.24 },
    { skill_id: "aws", skill: "AWS", level: "preferred", market_share: 0.38 },
    { skill_id: "kafka", skill: "Kafka", level: "required", market_share: 0.31 },
  ],
  weak: [
    m("Hibernate", "preferred", { relation: "child", via: "Spring Data JPA" }),
    m("Docker", "required", { evidence: "listed" }),
  ],
  strong: [m("Java", "required"), m("Spring Boot", "required")],
};

test("3 nhóm theo thứ tự, bắt buộc còn thiếu ở đầu, cùng mức thì thị trường cần nhiều hơn trước", () => {
  const groups = gapGroups(gap);
  assert.deepEqual(groups.map((g) => g.group), ["missing", "weak", "strong"]);
  assert.deepEqual(groups[0].items.map((s) => s.skill), ["Kafka", "AWS", "Kubernetes"]);
  assert.deepEqual(groups[1].items.map((s) => s.skill), ["Docker", "Hibernate"]);

  const req = gapGroups(gap, true);
  assert.deepEqual(req.map((g) => g.items.map((s) => s.skill)), [["Kafka"], ["Docker"], ["Java", "Spring Boot"]]);
  assert.deepEqual(gapCounts(gap), { all: 7, required: 4 });
});

test("nhãn và việc nên làm theo từng nhóm; chưa có đoạn trích thì nói đúng điều đã biết", () => {
  const [missing, weak, strong] = gapGroups(gap);
  const docker = weak.items[0];
  const hibernate = weak.items[1];
  assert.equal(weakReason(hibernate as never), "qua Spring Data JPA");
  assert.equal(weakReason(docker as never), "chỉ liệt kê");
  assert.equal(weakReason(m("Redis", "preferred", { evidence: "user_added" }) as never), "bạn tự thêm");

  assert.equal(cvFallback(missing.items[0]), "Không thấy trong CV");
  assert.equal(cvFallback(docker), "Có trong mục Kỹ năng của CV");
  assert.equal(cvFallback(hibernate), "Có kỹ năng liên quan: Spring Data JPA");
  assert.equal(cvFallback(strong.items[0]), "Có trong kinh nghiệm / dự án");

  assert.deepEqual(nextStep(missing.items[0]), { text: "Đã dùng thật? Thêm vào Hồ sơ CV", link: true });
  assert.match(nextStep(docker)?.text ?? "", /có bằng chứng/);
  assert.match(nextStep(hibernate)?.text ?? "", /một phần điểm/);
  assert.equal(nextStep(strong.items[0]), null);
});

test("% thị trường, tên mục CV, tô vàng tên kỹ năng trong đoạn trích", () => {
  assert.equal(shareText(0.31), "31% tin");
  assert.equal(shareText(0.004), "<1% tin");
  assert.equal(shareText(null), null);
  assert.equal(sectionLabel("experience"), "Kinh nghiệm");
  assert.equal(sectionLabel(null), null);

  const parts = highlightParts("Dùng Spring Data JPA và spring data jpa cho JPA", ["Spring Data JPA", "JPA"]);
  assert.equal(parts.map((p) => p.text).join(""), "Dùng Spring Data JPA và spring data jpa cho JPA");
  assert.deepEqual(parts.filter((p) => p.hit).map((p) => p.text), ["Spring Data JPA", "spring data jpa", "JPA"]);
  assert.deepEqual(highlightParts("C++ (C#)", ["C++"]), [
    { text: "C++", hit: true },
    { text: " (C#)", hit: false },
  ]);
});

test("dữ liệu mẫu có đoạn trích JD lấy đúng câu trong JD dán, đoạn trích CV, % thị trường", () => {
  const text = `Mô tả công việc. Xây dựng hệ thống xử lý sự kiện với Kafka. Viết API bằng Java 17. ${"Quyền lợi tốt. ".repeat(40)}`;
  const r = mockSingleMatch("cv", { kind: "text", text });
  const kafka = r.gap.missing.find((s) => s.skill === "Kafka");
  assert.equal(kafka?.jd_snippet, "Xây dựng hệ thống xử lý sự kiện với Kafka.");
  assert.equal(kafka?.market_share, 0.31);
  const java = r.gap.strong.find((s) => s.skill === "Java");
  assert.equal(java?.cv_section, "experience");
  assert.match(java?.cv_snippet ?? "", /Java 17/);
});
