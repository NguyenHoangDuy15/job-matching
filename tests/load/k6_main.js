// S7-T06: Kịch bản kiểm thử tải k6 (mặc định 20 VU đồng thời; K6_SMOKE=1 chạy thử 2 VU / 30s).
// Chạy thử:   K6_SMOKE=1 K6_WEB_URL=https://staging.example k6 run tests/load/k6_main.js
// Chạy chính: K6_WEB_URL=... K6_API_URL=... k6 run --summary-export reports/k6_summary.json tests/load/k6_main.js
// Tuyệt đối không commit mật khẩu/token; toàn bộ tài khoản test lấy qua biến môi trường.

import http from "k6/http";
import { check, group, sleep } from "k6";
import { Rate } from "k6/metrics";

const isSmoke = __ENV.K6_SMOKE === "1";
const WEB_URL = (__ENV.K6_WEB_URL || "http://localhost:3000").replace(/\/+$/, "");
const API_URL = (__ENV.K6_API_URL || "").replace(/\/+$/, "");
const SUPABASE_URL = (__ENV.K6_SUPABASE_URL || "").replace(/\/+$/, "");
const SUPABASE_KEY = __ENV.K6_SUPABASE_PUBLISHABLE_KEY || "";
const SEEKER_EMAIL = __ENV.K6_SEEKER_EMAIL || "";
const SEEKER_PASSWORD = __ENV.K6_SEEKER_PASSWORD || "";
const SEEKER_CV_ID = __ENV.K6_SEEKER_CV_ID || "";
const JOB_PUBLIC_ID = __ENV.K6_JOB_PUBLIC_ID || "";
const HR_JOB_ID = __ENV.K6_HR_JOB_ID || "";

const rateLimitedRate = new Rate("http_429_rate");

export const options = {
  stages: isSmoke
    ? [
        { duration: "10s", target: 2 },
        { duration: "15s", target: 2 },
        { duration: "5s", target: 0 },
      ]
    : [
        { duration: "1m", target: 20 }, // ramp 0 → 20 VU
        { duration: "5m", target: 20 }, // giữ ổn định 20 VU
        { duration: "30s", target: 0 }, // ramp down
      ],
  thresholds: {
    http_req_failed: ["rate<0.01"],
    "http_req_duration{group:read}": ["p(95)<1500", "p(99)<3000"],
    "http_req_duration{group:match}": ["p(95)<3000"],
    http_429_rate: ["rate<0.05"],
    checks: ["rate>0.99"],
  },
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "p(99)", "max"],
};

const SEARCH_QUERIES = [
  "q=python&tinh=1",
  "q=java&tinh=79",
  "q=react",
  "q=data",
  "q=devops",
];

/** Đăng nhập tài khoản seeker test 1 lần trong setup() nếu đủ biến môi trường; không in token ra log. */
export function setup() {
  let seekerToken = null;
  if (SUPABASE_URL && SUPABASE_KEY && SEEKER_EMAIL && SEEKER_PASSWORD) {
    const res = http.post(
      `${SUPABASE_URL}/auth/v1/token?grant_type=password`,
      JSON.stringify({ email: SEEKER_EMAIL, password: SEEKER_PASSWORD }),
      {
        headers: {
          apikey: SUPABASE_KEY,
          "Content-Type": "application/json",
        },
        tags: { group: "auth", name: "supabase_signin" },
      },
    );
    if (res.status === 200) {
      const body = res.json();
      if (body && typeof body.access_token === "string") {
        seekerToken = body.access_token;
      }
    }
  }
  return { seekerToken };
}

function record429(res) {
  rateLimitedRate.add(res.status === 429);
}

export default function (data) {
  const qs = SEARCH_QUERIES[(__VU + __ITER) % SEARCH_QUERIES.length];

  // 1. Tìm việc có lọc (trang đọc công khai)
  group("tim-viec", () => {
    const res = http.get(`${WEB_URL}/viec-lam?${qs}`, {
      tags: { group: "read", name: "web_viec_lam" },
    });
    record429(res);
    check(res, {
      "viec-lam 200": (r) => r.status === 200,
    });
  });

  sleep(0.5 + Math.random());

  // 2. Health check nhẹ Web (và API nếu cấu hình)
  group("healthz", () => {
    const webHealth = http.get(`${WEB_URL}/healthz`, {
      tags: { group: "read", name: "web_healthz" },
    });
    record429(webHealth);
    check(webHealth, {
      "web /healthz 200": (r) => r.status === 200,
    });

    if (API_URL) {
      const apiHealth = http.get(`${API_URL}/healthz`, {
        tags: { group: "read", name: "api_healthz" },
      });
      record429(apiHealth);
      check(apiHealth, {
        "api /healthz 200": (r) => r.status === 200,
      });
    }
  });

  // 3. Xem chi tiết tin (nếu cấu hình K6_JOB_PUBLIC_ID)
  if (JOB_PUBLIC_ID) {
    group("chi-tiet-tin", () => {
      const res = http.get(`${WEB_URL}/viec-lam/${JOB_PUBLIC_ID}`, {
        tags: { group: "read", name: "web_job_detail" },
      });
      record429(res);
      check(res, {
        "chi-tiet-tin 200": (r) => r.status === 200,
      });
    });
  }

  sleep(0.5 + Math.random());

  // 4. Gợi ý việc làm cho seeker đã đăng nhập (chỉ chạy khi có API_URL + token + CV test)
  if (API_URL && data && data.seekerToken && SEEKER_CV_ID) {
    group("match-jobs", () => {
      const res = http.post(
        `${API_URL}/match/jobs`,
        JSON.stringify({ cv_id: SEEKER_CV_ID, top_n: 10 }),
        {
          headers: {
            Authorization: `Bearer ${data.seekerToken}`,
            "Content-Type": "application/json",
          },
          tags: { group: "match", name: "api_match_jobs" },
        },
      );
      record429(res);
      check(res, {
        "match/jobs 200 hoặc 429": (r) => r.status === 200 || r.status === 429,
      });
    });
  }

  // 5. Trang danh sách ứng viên HR (kiểm bảo vệ route / tải trang)
  if (HR_JOB_ID) {
    group("hr-ung-vien", () => {
      const res = http.get(`${WEB_URL}/hr/tin-tuyen-dung/${HR_JOB_ID}/ung-vien`, {
        redirects: 0,
        tags: { group: "read", name: "web_hr_candidates" },
      });
      record429(res);
      check(res, {
        "hr-ung-vien 200 hoặc 307/303": (r) =>
          r.status === 200 || r.status === 303 || r.status === 307,
      });
    });
  }

  sleep(1);
}
