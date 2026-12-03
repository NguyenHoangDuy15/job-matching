// Xác định IP máy khách cho rate limit (S7-T04). KHÔNG tin tùy ý X-Forwarded-For:
// - CLIENT_IP_HEADER (nếu đặt): chỉ đọc đúng header đó (header do nền tảng/proxy tin cậy gán).
// - Mặc định: header do nền tảng đặt (cf-connecting-ip, x-vercel-forwarded-for, x-real-ip).
// - X-Forwarded-For chỉ dùng khi TRUST_X_FORWARDED_FOR=1, và lấy phần tử CUỐI (do proxy tin cậy nối vào).
// - IPv6 gom về tiền tố /64 để một máy không né giới hạn bằng cách đổi 64-bit cuối.

type HeaderReader = { get(name: string): string | null };

const IPV4 = /^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$/;
const DEFAULT_HEADERS = ["cf-connecting-ip", "x-vercel-forwarded-for", "x-real-ip"] as const;

export const UNKNOWN_IP = "unknown";

function expandIpv6(raw: string): string[] | null {
  let addr = raw.toLowerCase();
  const zone = addr.indexOf("%");
  if (zone >= 0) addr = addr.slice(0, zone);
  if (!/^[0-9a-f:.]+$/.test(addr) || addr.length > 45) return null;

  // Đuôi IPv4 nhúng (::ffff:1.2.3.4) đổi sang 2 nhóm hex
  const lastColon = addr.lastIndexOf(":");
  const tail = addr.slice(lastColon + 1);
  if (tail.includes(".")) {
    if (!IPV4.test(tail)) return null;
    const [a, b, c, d] = tail.split(".").map(Number);
    addr = `${addr.slice(0, lastColon + 1)}${((a << 8) | b).toString(16)}:${((c << 8) | d).toString(16)}`;
  }

  const halves = addr.split("::");
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(":") : [];
  const rest = halves.length === 2 && halves[1] ? halves[1].split(":") : [];
  const missing = 8 - head.length - rest.length;
  if (halves.length === 2 ? missing < 1 : head.length !== 8) return null;
  const groups = halves.length === 2 ? [...head, ...Array(missing).fill("0"), ...rest] : head;
  if (groups.length !== 8 || groups.some((g) => !/^[0-9a-f]{1,4}$/.test(g))) return null;
  return groups.map((g) => g.padStart(4, "0"));
}

/** Chuẩn hóa một địa chỉ IP; trả null nếu không hợp lệ. IPv6 → tiền tố /64. */
export function normalizeIp(raw: string | null | undefined): string | null {
  const value = (raw ?? "").trim();
  if (!value) return null;
  if (IPV4.test(value)) return value;
  const groups = expandIpv6(value.replace(/^\[|\]$/g, ""));
  if (!groups) return null;
  // IPv4-mapped ::ffff:a.b.c.d → IPv4 thật
  if (groups.slice(0, 5).every((g) => g === "0000") && groups[5] === "ffff") {
    const hi = Number.parseInt(groups[6], 16);
    const lo = Number.parseInt(groups[7], 16);
    return `${hi >> 8}.${hi & 255}.${lo >> 8}.${lo & 255}`;
  }
  return `${groups.slice(0, 4).join(":")}::/64`;
}

export type ClientIpEnv = {
  CLIENT_IP_HEADER?: string;
  TRUST_X_FORWARDED_FOR?: string;
};

export function getClientIp(headers: HeaderReader, env: ClientIpEnv = {}): string {
  const pinned = (env.CLIENT_IP_HEADER ?? "").trim().toLowerCase();
  const names = pinned ? [pinned] : [...DEFAULT_HEADERS];
  for (const name of names) {
    const ip = normalizeIp(headers.get(name));
    if (ip) return ip;
  }
  if (!pinned && env.TRUST_X_FORWARDED_FOR === "1") {
    const parts = (headers.get("x-forwarded-for") ?? "").split(",");
    const ip = normalizeIp(parts[parts.length - 1]);
    if (ip) return ip;
  }
  return UNKNOWN_IP;
}
