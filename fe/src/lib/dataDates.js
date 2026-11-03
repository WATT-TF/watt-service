// 자료 기준(공개 상한) 날짜 계산. 홈의 조회 기간 빠른 선택은 실제 오늘이 아니라 공개 상한에서 거꾸로 센다.
// (보관함·검증로그처럼 실제 시각을 거르는 목록은 lib/dates.js 의 서버 오늘 기준을 쓴다.)

const pad = (n) => String(n).padStart(2, "0");
export const ymd = (d) => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
const parse = (s) => new Date(`${s}T00:00:00Z`);

export function addDays(day, n) {
  const d = parse(day);
  d.setUTCDate(d.getUTCDate() + n);
  return ymd(d);
}

export const maxDay = (a, b) => (a > b ? a : b);
export const minDay = (a, b) => (a < b ? a : b);

// 최근 n일: 공개 상한을 끝으로 n일. 데이터 하한보다 앞이면 하한에서 자른다.
export function recentDays(publicUntil, n, min) {
  return { start: maxDay(addDays(publicUntil, -(n - 1)), min), end: publicUntil };
}

// 최근 완료월: 공개 상한이 그달 말일이면 그달, 아니면 전달.
export function lastCompleteMonth(publicUntil, min) {
  const d = parse(publicUntil);
  const monthEnd = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0));
  const end = ymd(monthEnd) === publicUntil ? publicUntil : ymd(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 0)));
  const e = parse(end);
  return { start: maxDay(ymd(new Date(Date.UTC(e.getUTCFullYear(), e.getUTCMonth(), 1))), min), end };
}

// 달력 한 달(일요일 시작). 각 칸 { day: "YYYY-MM-DD", inMonth }
export function monthGrid(year, month) {
  const first = new Date(Date.UTC(year, month - 1, 1));
  const start = new Date(first);
  start.setUTCDate(1 - first.getUTCDay());
  const weeks = [];
  for (let w = 0; w < 6; w += 1) {
    const row = [];
    for (let i = 0; i < 7; i += 1) {
      const d = new Date(start);
      d.setUTCDate(start.getUTCDate() + w * 7 + i);
      row.push({ day: ymd(d), inMonth: d.getUTCMonth() === month - 1 });
    }
    if (w >= 4 && !row.some((c) => c.inMonth)) break;
    weeks.push(row);
  }
  return weeks;
}

// "2026-08-01" ~ "2026-08-31" → "2026.08.01–08.31"(같은 해) / "2025.12.29–2026.01.04"
export function periodLabel({ start, end }) {
  const s = start.replaceAll("-", ".");
  if (start === end) return s;
  return start.slice(0, 4) === end.slice(0, 4) ? `${s}–${end.slice(5).replace("-", ".")}` : `${s}–${end.replaceAll("-", ".")}`;
}

// 메인 조회 조건 칩: "2026-10-01 – 10-31"(같은 해) / "2025-12-29 – 2026-01-04" / 하루면 그날만
export function periodDashLabel({ start, end }) {
  if (start === end) return start;
  return start.slice(0, 4) === end.slice(0, 4) ? `${start} – ${end.slice(5)}` : `${start} – ${end}`;
}

// 이어진 시각끼리 묶는다: [2,3,4,6] → [[2,4],[6,6]]
function hourRuns(hours) {
  const runs = [];
  for (const h of [...new Set(hours)].sort((a, b) => a - b)) {
    const last = runs[runs.length - 1];
    if (last && h === last[1] + 1) last[1] = h;
    else runs.push([h, h]);
  }
  return runs;
}

// SMP 시간 열은 구간이 끝나는 시각(README 37행: "07시" = 06:00~07:00).
// [19] → "19시(18:00~19:00)", [2,3,4,5,6] → "02~06시(01:00~06:00)". 떨어진 시각은 쉼표로 잇는다.
export function settleHoursLabel(hours = []) {
  return hourRuns(hours)
    .map(([a, b]) => (a === b ? `${pad(a)}시(${pad(a - 1)}:00~${pad(a)}:00)` : `${pad(a)}~${pad(b)}시(${pad(a - 1)}:00~${pad(b)}:00)`))
    .join(", ");
}

// 메인 카드 칸 제목용 짧은 표기: [17] → "17시", [2,3,4,5,6] → "02~06시", [3,5] → "03·05시"
export function settleHoursShort(hours = []) {
  const runs = hourRuns(hours);
  return runs.length ? `${runs.map(([a, b]) => (a === b ? pad(a) : `${pad(a)}~${pad(b)}`)).join("·")}시` : "";
}
