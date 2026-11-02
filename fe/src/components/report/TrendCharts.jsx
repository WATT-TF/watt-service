// 최근 13개월 추이(시안 ④). 막대·선 위치만 값으로 정하고 라벨은 본문 JSON 의 display 를 그대로 쓴다.
// 자료가 없는 달(available=false)은 막대를 그리지 않고 선도 잇지 않는다(계약 trend_13m). 설비 구성이 바뀐 달은 ◆로 표시한다.
import { niceTop, tick } from "./chartScale.js";

const W = 900, L = 52, R = 14;
const xLabel = (m) => `${m.month.slice(2, 4)}.${m.month.slice(5, 7)}${m.composition_changed ? " ◆" : ""}`;

function Grid({ top, y, steps, fmt = tick }) {
  return Array.from({ length: steps + 1 }, (_, k) => {
    const v = (top * (steps - k)) / steps;
    return (
      <g key={k}>
        <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="rw-chart__grid" />
        <text x={L - 8} y={y(v) + 4} textAnchor="end" className="rw-chart__axis">{fmt(v)}</text>
      </g>
    );
  });
}

export function TrendBars({ months, ariaLabel }) {
  const H = 210, T = 22, B = 26;
  const plotH = H - T - B;
  const top = niceTop(Math.max(0, ...months.map((m) => m.generation.value ?? 0)) * 1.12);
  const y = (v) => T + plotH - (plotH * v) / top;
  const gw = (W - L - R) / months.length;
  const bw = gw * 0.62;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rw-chart" role="img" aria-label={ariaLabel}>
      <Grid top={top} y={y} steps={4} />
      {months.map((m, i) => {
        const x = L + gw * i + (gw - bw) / 2;
        const last = i === months.length - 1;
        const v = m.available ? m.generation.value : null;
        return (
          <g key={m.month}>
            {v == null
              ? <text x={x + bw / 2} y={T + plotH - 4} textAnchor="middle" className="rw-chart__axis">·</text>
              : <>
                <rect x={x} y={y(v)} width={bw} height={Math.max(0, T + plotH - y(v))} rx="2" className={last ? "rw-chart__bar--cur" : "rw-chart__bar--soft"} />
                <text x={x + bw / 2} y={y(v) - 6} textAnchor="middle" className="rw-chart__val rw-chart__val--cur">{m.generation.display}</text>
              </>}
            <text x={L + gw * i + gw / 2} y={H - 6} textAnchor="middle" className="rw-chart__axis">{xLabel(m)}</text>
          </g>
        );
      })}
    </svg>
  );
}

// 추정 정산액 선. 높이는 만 원 눈금(value ÷ 10,000)으로 그린다. 끊긴 달 앞뒤는 잇지 않는다.
export function TrendLine({ months, ariaLabel }) {
  const H = 200, T = 26, B = 26;
  const plotH = H - T - B;
  const man = months.map((m) => (m.available && m.settlement.value != null ? m.settlement.value / 10000 : null));
  const top = niceTop(Math.max(0, ...man.filter((v) => v != null)) * 1.15);
  const y = (v) => T + plotH - (plotH * v) / top;
  const gw = (W - L - R) / months.length;
  const x = (i) => L + gw * i + gw / 2;
  const runs = [];
  man.forEach((v, i) => {
    if (v == null) return;
    if (i > 0 && man[i - 1] != null) runs[runs.length - 1].push(i);
    else runs.push([i]);
  });
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rw-chart" role="img" aria-label={ariaLabel}>
      <Grid top={top} y={y} steps={4} />
      {runs.map((run) => (
        <g key={run[0]}>
          {run.length > 1 && <path d={`M${x(run[0])},${T + plotH} ${run.map((i) => `L${x(i)},${y(man[i])}`).join(" ")} L${x(run[run.length - 1])},${T + plotH} Z`} className="rw-chart__area" />}
          <polyline points={run.map((i) => `${x(i)},${y(man[i])}`).join(" ")} className="rw-chart__line" />
        </g>
      ))}
      {months.map((m, i) => (
        <g key={m.month}>
          {man[i] != null && (
            <>
              <circle cx={x(i)} cy={y(man[i])} r={i === months.length - 1 ? 4.5 : 3.2} className={i === months.length - 1 ? "rw-chart__dot rw-chart__dot--last" : "rw-chart__dot"} />
              <text x={x(i)} y={y(man[i]) - 9} textAnchor="middle" className="rw-chart__val rw-chart__val--cur">{m.settlement.display}</text>
            </>
          )}
          {man[i] == null && <text x={x(i)} y={T + plotH - 4} textAnchor="middle" className="rw-chart__axis">·</text>}
          <text x={x(i)} y={H - 6} textAnchor="middle" className="rw-chart__axis">{xLabel(m)}</text>
        </g>
      ))}
    </svg>
  );
}
