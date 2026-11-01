import { settleHoursLabel } from "../lib/dataDates.js";

// 시간별 SMP 선 그래프. 값은 응답 그대로 그린다. null 은 0으로 그리지 않고 선을 끊는다.
// 시간은 정산시간(구간이 끝나는 시각, README 37행): 19시 = 18:00~19:00.
export default function SmpChart({ hourly = [], detailed = false, label }) {
  const W = detailed ? 520 : 880;
  const H = detailed ? 230 : 120;
  const P = detailed ? { l: 40, r: 10, t: 10, b: 28 } : { l: 8, r: 8, t: 8, b: 22 };
  const vals = hourly.map((h) => h.value).filter((v) => typeof v === "number" && Number.isFinite(v));
  if (!vals.length) return <p className="h-muted">시간별 값이 없어요.</p>;

  const hi = detailed ? Math.ceil(Math.max(...vals) / 50) * 50 : Math.max(...vals) * 1.05;
  const lo = detailed ? 0 : Math.min(...vals) * 0.9;
  const x = (hour) => P.l + ((hour - 1) * (W - P.l - P.r)) / 23;
  const y = (v) => P.t + ((hi - v) * (H - P.t - P.b)) / (hi - lo || 1);

  // 결측에서 끊긴 구간마다 선을 따로 그린다
  const segments = [];
  let seg = [];
  for (const h of hourly) {
    if (typeof h.value === "number" && Number.isFinite(h.value)) seg.push(h);
    else if (seg.length) { segments.push(seg); seg = []; }
  }
  if (seg.length) segments.push(seg);
  const line = (s) => s.map((h, i) => `${i ? "L" : "M"}${x(h.hour).toFixed(1)},${y(h.value).toFixed(1)}`).join(" ");
  const area = (s) => `${line(s)} L${x(s[s.length - 1].hour).toFixed(1)},${H - P.b} L${x(s[0].hour).toFixed(1)},${H - P.b} Z`;
  const step = hi > 200 ? 100 : 50;
  const yTicks = detailed ? Array.from({ length: Math.floor(hi / step) + 1 }, (_, i) => i * step) : [];
  const xTicks = detailed ? [1, 6, 12, 18, 24] : [1, 12, 24];

  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label ?? "시간별 SMP 선 그래프"} className="h-chart">
      {yTicks.map((t) => (
        <g key={t}>
          <line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="var(--w-chart-grid)" />
          <text x={P.l - 6} y={y(t) + 4} textAnchor="end" className="h-chart__tick">{Math.round(t)}</text>
        </g>
      ))}
      <line x1={P.l} x2={W - P.r} y1={H - P.b} y2={H - P.b} stroke="var(--w-line)" />
      {segments.map((s) => <path key={`a${s[0].hour}`} d={area(s)} fill="var(--w-chart-fill)" stroke="none" />)}
      {segments.map((s) => <path key={`l${s[0].hour}`} d={line(s)} fill="none" stroke="var(--w-chart)" strokeWidth={detailed ? 2 : 2.2} vectorEffect="non-scaling-stroke" />)}
      {detailed && hourly.filter((h) => typeof h.value === "number").map((h) => (
        <circle key={h.hour} cx={x(h.hour)} cy={y(h.value)} r="3.2" fill="var(--w-chart)">
          <title>{`정산시간 ${settleHoursLabel([h.hour])} ${h.value.toFixed(2)} 원/kWh`}</title>
        </circle>
      ))}
      {xTicks.map((h) => (
        <text key={h} x={x(h)} y={H - 6} textAnchor={h === 1 ? "start" : h === 24 ? "end" : "middle"} className="h-chart__tick">{String(h).padStart(2, "0")}시</text>
      ))}
    </svg>
  );
}
