// S7-D04 · EN-07: kiểm thử tải Top N trên API đã triển khai, 20 người dùng đồng thời.
// AC: p95 POST /match/jobs ≤ 3 giây.
//
//   k6 run -e API_URL=https://jobmatch-cv-api.onrender.com -e USERS_FILE=data/load/users.json \
//          tests/load/topn.js
//
// USERS_FILE (gitignored, do scripts/load_tokens.py tạo): [{"token": "<JWT>", "cv_id": "<uuid>"}, …]
// — MỖI người ảo một tài khoản người tìm việc thử riêng (API giới hạn 20 lượt/phút/người: dùng
// chung một tài khoản là đo bộ giới hạn chứ không đo tải). Ghi production: mỗi lượt thêm 1 dòng
// app.match_requests của tài khoản thử → dọn bằng scripts/load_tokens.py --cleanup.
import http from "k6/http";
import { check, sleep } from "k6";
import { SharedArray } from "k6/data";
import { Trend } from "k6/metrics";

const users = new SharedArray("users", () => JSON.parse(open(__ENV.USERS_FILE)));
const API = __ENV.API_URL;
const VUS = Number(__ENV.VUS || 20);

// Thời gian từng bước phía server (header Server-Timing của API)
const steps = ["cv_read", "cv_embed", "rank", "still_open", "save", "total"];
const trends = Object.fromEntries(steps.map((s) => [s, new Trend(`server_${s}`, true)]));

export const options = {
  setupTimeout: "6m", // Render Free có thể đang ngủ: thức + nạp kho tin vài phút
  scenarios: {
    topn: {
      executor: "ramping-vus",
      startVUs: 0,
      stages: [
        { duration: "10s", target: VUS }, // vào dần trong 10 giây
        { duration: __ENV.HOLD || "3m", target: VUS }, // giữ 20 người
        { duration: "5s", target: 0 },
      ],
      gracefulRampDown: "30s",
    },
  },
  thresholds: {
    "http_req_duration{name:topn}": ["p(95)<3000"], // AC EN-07
    "checks{name:topn}": ["rate>0.99"],
  },
};

// N và bộ lọc thay đổi như người dùng thật (giống scripts/perf_match.py)
const VARIANTS = [
  { top_n: 5, filters: {} },
  { top_n: 10, filters: {} },
  { top_n: 20, filters: {} },
  { top_n: 50, filters: {} },
  { top_n: 10, filters: { provinces: [1] } },
  { top_n: 10, filters: { provinces: [79], work_modes: ["onsite", "hybrid"] } },
];

export function setup() {
  // Đánh thức Render và chờ kho tin sẵn sàng trước khi đo (tối đa ~5 phút)
  for (let i = 0; i < 30; i++) {
    const r = http.get(`${API}/health`, { timeout: "90s" });
    if (r.status === 200 && r.json("matcher.ready")) return;
    sleep(10);
  }
  throw new Error("API chưa sẵn sàng (matcher.ready = false)");
}

export default function () {
  const u = users[(__VU - 1) % users.length];
  const v = VARIANTS[(__ITER + __VU) % VARIANTS.length];
  const r = http.post(`${API}/match/jobs`, JSON.stringify({ cv_id: u.cv_id, ...v }), {
    headers: { Authorization: `Bearer ${u.token}`, "Content-Type": "application/json" },
    tags: { name: "topn" },
    timeout: "60s",
  });
  check(r, { "200": (x) => x.status === 200 }, { name: "topn" });
  for (const part of (r.headers["Server-Timing"] || "").split(",")) {
    const [name, dur] = part.trim().split(";dur=");
    if (trends[name]) trends[name].add(Number(dur));
  }
  sleep(3 + Math.random() * 5); // đọc kết quả 3–8 giây
}
