import { fmtSmp } from "../lib/smp.js";

// 일별 SMP 추이: 조회 기간(실선)과 전년 같은 기간(점선). 값은 응답 그대로 그린다.
// 가로축은 조회 기간의 날짜이고, 전년 값은 같은 월·일에 겹친다(빈 날은 선을 끊는다).
const W = 880;
const H = 240;
const P = { l: 44, r: 12, t: 14, b: 28 };

const monthDay = (day) => day.slice(5);

function path(points) {
  const parts = [];
  let open = false;
  for (const p of points) {
    if (p == null) { open = false; continue; }
    parts.push(`${open ? "L" : "M"}${p.x.toFixed(1)},${p.y.toFixed(1)}`);
    open = true;
  }
  return parts.join(" ");
}

export default function SmpTrendChart({ daily = [], prevDaily = [], unit, label }) {
  if (!daily.length) return <p className="h-muted">이 기간에는 일별 값이 없어요.</p>;
  const days = daily.map((d) => d.date);
  const prevByMd = new Map(prevDaily.map((d) => [monthDay(d.date), d.value]));
  const vals = [...daily.map((d) => d.value), ...prevDaily.map((d) => d.value)];
  const step = 25;
  const hi = Math.ceil(Math.max(...vals) / step) * step;
  const lo = Math.max(0, Math.floor(Math.min(...vals) / step) * step);
  const x = (i) => P.l + (days.length === 1 ? (W - P.l - P.r) / 2 : (i * (W - P.l - P.r)) / (days.length - 1));
  const y = (v) => P.t + ((hi - v) * (H - P.t - P.b)) / (hi - lo || 1);

  const cur = daily.map((d, i) => ({ x: x(i), y: y(d.value) }));
  const prev = days.map((day, i) => (prevByMd.has(monthDay(day)) ? { x: x(i), y: y(prevByMd.get(monthDay(day))) } : null));
  const yTicks = Array.from({ length: Math.round((hi - lo) / step) + 1 }, (_, i) => lo + i * step);
  const every = Math.max(1, Math.ceil(days.length / 8));
  const lastIdx = days.length - 1; // 마지막 날 라벨과 겹치는 가까운 눈금은 뺀다
  const xTicks = days.map((day, i) => ({ day, i })).filter(({ i }) => i === lastIdx || (i % every === 0 && lastIdx - i >= every / 2));

  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label ?? "일별 SMP 추이"} className="h-chart">
      {yTicks.map((t) => (
        <g key={t}>
          <line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="var(--w-chart-grid)" />
          <text x={P.l - 6} y={y(t) + 4} textAnchor="end" className="h-chart__tick">{t}</text>
        </g>
      ))}
      <line x1={P.l} x2={W - P.r} y1={H - P.b} y2={H - P.b} stroke="var(--w-line)" />
      <path d={path(prev)} fill="none" stroke="var(--w-chart-compare)" strokeWidth={1.6} strokeDasharray="5 4" vectorEffect="non-scaling-stroke" />
      <path d={path(cur)} fill="none" stroke="var(--w-chart)" strokeWidth={2.2} vectorEffect="non-scaling-stroke" />
      {daily.map((d, i) => (
        <circle key={d.date} cx={x(i)} cy={y(d.value)} r={days.length > 45 ? 0 : 2.6} fill="var(--w-chart)">
          <title>{`${d.date} ${fmtSmp(d.value)} ${unit}`}</title>
        </circle>
      ))}
      {xTicks.map(({ day, i }) => (
        <text key={day} x={x(i)} y={H - 8} textAnchor={i === 0 ? "start" : i === days.length - 1 ? "end" : "middle"} className="h-chart__tick">{monthDay(day)}</text>
      ))}
    </svg>
  );
}
