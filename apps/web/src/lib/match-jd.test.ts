// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { allowedRolesFor, seekerTools } from "./auth-rules.ts";
import {
  checkJdText,
  describeJdInput,
  JD_MAX_CHARS,
  JD_MIN_CHARS,
  jdHref,
  normalizeJdText,
  parseJdParams,
  toSingleJdBody,
} from "./match-jd.ts";

const JOB = "6b1e2f0c-1d2e-4a4b-8c5d-0a1b2c3d4e5f";
const CV = "2f0c1d2e-3a4b-4c5d-8e9f-0a1b2c3d4e5f";

test("URL: có tin thì mở tab Chọn tin, giá trị lạ bị bỏ, ghi lại ra đúng lựa chọn", () => {
  assert.deepEqual(parseJdParams({}), { tab: "tin", jobId: null, cvId: null });
  assert.deepEqual(parseJdParams({ tin: JOB.toUpperCase(), cv: CV }), { tab: "tin", jobId: JOB, cvId: CV });
  assert.equal(parseJdParams({ cach: "van-ban" }).tab, "van-ban");
  assert.equal(parseJdParams({ cach: "khac", tin: "khong-phai-uuid" }).jobId, null);
  assert.equal(parseJdParams({ cach: "khac" }).tab, "tin");

  assert.equal(jdHref({ tab: "tin", jobId: null, cvId: null }), "/cham-do-khop");
  assert.equal(jdHref({ tab: "tin", jobId: JOB, cvId: CV }), `/cham-do-khop?tin=${JOB}&cv=${CV}`);
  assert.equal(jdHref({ tab: "tep", jobId: null, cvId: CV }), `/cham-do-khop?cv=${CV}&cach=tep`);
  const back = Object.fromEntries(new URLSearchParams(jdHref({ tab: "van-ban", jobId: JOB, cvId: CV }).split("?")[1]));
  assert.deepEqual(parseJdParams(back), { tab: "van-ban", jobId: JOB, cvId: CV });
});

test("văn bản JD: gọn khoảng trắng, giữ xuống dòng, kiểm độ dài sau khi gọn", () => {
  assert.equal(normalizeJdText("  Yêu cầu:\r\n\r\n\r\n\r\n-  Java \t 3 năm\u00a0\u00a0trở lên  "), "Yêu cầu:\n\n- Java 3 năm trở lên");

  assert.equal(checkJdText("   ").ok, false);
  const short = checkJdText("Tuyển Java developer");
  assert.equal(short.ok, false);
  assert.match(!short.ok ? short.error : "", /quá ngắn \(20 ký tự\)/);
  // Nhiều khoảng trắng không được tính để vượt ngưỡng tối thiểu.
  assert.equal(checkJdText(`${"a ".repeat(50)}${" ".repeat(500)}`).ok, false);

  const ok = checkJdText(`Mô tả công việc\n\n${"x".repeat(JD_MIN_CHARS)}`);
  assert.equal(ok.ok, true);
  assert.equal(checkJdText("y".repeat(JD_MAX_CHARS + 1)).ok, false);
});

test("body POST /match/single-jd: tin → job_public_id, văn bản → jd_text, file → multipart", () => {
  assert.deepEqual(toSingleJdBody(CV, { kind: "job", publicId: JOB, title: "Backend" }), {
    json: { cv_id: CV, job_public_id: JOB },
  });
  assert.deepEqual(toSingleJdBody(CV, { kind: "text", text: "JD" }), { json: { cv_id: CV, jd_text: "JD" } });

  const file = new File([new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d])], "JD_Backend.pdf", { type: "application/pdf" });
  const body = toSingleJdBody(CV, { kind: "file", file });
  assert.ok("form" in body);
  assert.equal(body.form.get("cv_id"), CV);
  assert.equal((body.form.get("file") as File).name, "JD_Backend.pdf");

  assert.equal(describeJdInput({ kind: "job", publicId: JOB, title: "Backend" }), 'tin "Backend"');
  assert.equal(describeJdInput({ kind: "text", text: "x".repeat(1240) }), "JD bạn dán (1.240 ký tự)");
  assert.equal(describeJdInput({ kind: "file", file }), "file JD_Backend.pdf");
});

test("Chấm độ khớp chỉ dành cho người tìm việc", () => {
  assert.deepEqual(allowedRolesFor("/cham-do-khop"), ["seeker"]);
  assert.deepEqual(allowedRolesFor("/viec-da-luu"), ["seeker"]);
  assert.deepEqual(allowedRolesFor("/ho-so/tai-cv"), ["seeker"]);
  assert.equal(allowedRolesFor("/viec-lam/abc"), null);
});

test("nút Chấm độ khớp (S5-H06): seeker dùng được, khách thấy rồi đăng nhập, HR / admin ẩn; link đúng tin + CV", () => {
  const s = (role: "seeker" | "hr" | "admin", status: "active" | "pending_hr" | "locked" = "active") => ({
    userId: "u",
    email: null,
    role,
    status,
    orgId: null,
  });
  assert.equal(seekerTools(null), "guest");
  assert.equal(seekerTools(s("seeker")), "seeker");
  assert.equal(seekerTools(s("seeker", "locked")), "none");
  assert.equal(seekerTools(s("hr")), "none");
  assert.equal(seekerTools(s("admin")), "none");
  // Trang tin: chỉ tin. Thẻ Top N: tin + CV đang chấm.
  assert.equal(jdHref({ tab: "tin", jobId: JOB, cvId: null }), `/cham-do-khop?tin=${JOB}`);
  assert.equal(jdHref({ tab: "tin", jobId: JOB, cvId: CV }), `/cham-do-khop?tin=${JOB}&cv=${CV}`);
});
