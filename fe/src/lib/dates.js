// 실제 시각 목록(보관함·검증로그)의 날짜 계산. 기준은 서버 오늘, 날짜는 한국 시간(+09:00).
import { serverNow } from "../api/client.js";

const KST_MS = 9 * 3600 * 1000;

// Date → "YYYY-MM-DD"(한국 시간)
export const kstDate = (d) => new Date(d.getTime() + KST_MS).toISOString().slice(0, 10);

// ISO 시각 → "YYYY.MM.DD HH:mm"(한국 시간)
export function formatDateTime(iso) {
  if (!iso) return "";
  const s = new Date(new Date(iso).getTime() + KST_MS).toISOString();
  return `${s.slice(0, 10).replaceAll("-", ".")} ${s.slice(11, 16)}`;
}

function shift(ymd, { days = 0, months = 0 }) {
  const d = new Date(`${ymd}T00:00:00Z`);
  if (months) d.setUTCMonth(d.getUTCMonth() + months);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

// 전일 기준 빠른 선택: 끝일은 전일, 시작일은 그 기간만큼 앞.
export const QUICK_RANGES = [
  { key: "day", label: "전일" },
  { key: "week", label: "최근 1주" },
  { key: "month", label: "최근 1달" },
  { key: "quarter", label: "최근 분기" },
];

export function quickRange(key) {
  const end = shift(kstDate(serverNow()), { days: -1 });
  const start = {
    day: end,
    week: shift(end, { days: -6 }),
    month: shift(shift(end, { months: -1 }), { days: 1 }),
    quarter: shift(shift(end, { months: -3 }), { days: 1 }),
  }[key];
  return { start, end };
}

// 지금 기간이 어느 빠른 선택과 같은지(버튼을 진하게 그릴 때)
export function matchQuick(start, end) {
  return QUICK_RANGES.find((r) => {
    const q = quickRange(r.key);
    return q.start === start && q.end === end;
  })?.key ?? null;
}
