// 최근 13개월 추이(시안 ④). 막대·선 위치만 값으로 정하고 라벨은 본문 JSON 의 display 를 그대로 쓴다.
// 자료가 없는 달(available=false)은 막대를 그리지 않고 선도 잇지 않는다(계약 trend_13m). 설비 구성이 바뀐 달은 ◆로 표시한다.
// 마우스가 닿은 달은 칸을 옅게 칠하고(두 그래프 같은 달 함께), 마우스가 있는 그래프에만 정보 카드를 띄운다.
// hover = { i: 달 순서, src: "bars" | "line" } | null 은 부모(MonthlySummary)가 들고 두 그래프에 같이 준다.
import { niceTop, tick } from "./chartScale.js";

const W = 900, L = 52, R = 14;
const xLabel = (m) => `${m.month.slice(2, 4)}.${m.month.slice(5, 7)}${m.composition_changed ? " ◆" : ""}`;
const monthName = (m) => `${m.month.slice(0, 4)}년 ${m.month.slice(5, 7)}월`;
const amount = (q) => (q?.value == null ? "—" : `${q.display} ${q.display_unit}`);
const noop = () => {};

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

// 마우스가 닿은 달의 세로 칸(그리드 위, 막대·선 아래)
function Band({ i, gw, y0, y1 }) {
  return i == null ? null : <rect x={L + gw * i} y={y0} width={gw} height={y1 - y0} rx="4" className="rw-chart__band" />;
}

// 달마다 세로 칸 전체를 받는 투명 칸(맨 위). 마우스는 지나가면 표시, 터치는 누르면 표시하고 같은 달을 다시 누르면 닫는다.
function HitCols({ n, gw, H, active, src, onHover }) {
  return Array.from({ length: n }, (_, i) => (
    <rect key={i} x={L + gw * i} y={0} width={gw} height={H} className="rw-chart__hit"
      onPointerEnter={(e) => { if (e.pointerType === "mouse") onHover({ i, src }); }}
      onPointerDown={(e) => { if (e.pointerType !== "mouse") onHover(active === i ? null : { i, src }); }} />
  ));
}

// 정보 카드. 앞쪽 달은 칸 오른쪽에, 뒤쪽 달은 칸 왼쪽에 붙여 그 달 막대·점을 가리지 않는다.
function TipCard({ m, i, n, gw, top, H, main }) {
  const right = i < n / 2;
  const left = ((right ? L + gw * (i + 1) : L + gw * i) / W) * 100;
  return (
    <div className={`rw-tip${right ? "" : " rw-tip--left"}`} style={{ left: `${left}%`, top: `${(top / H) * 100}%` }}>
      <strong>{monthName(m)}</strong>
      {m.available ? (
        <dl>
          <dt>발전량</dt><dd className={main === "generation" ? "is-main" : undefined}>{amount(m.generation)}</dd>
          <dt>추정 정산액</dt><dd className={main === "settlement" ? "is-main" : undefined}>{amount(m.settlement)}</dd>
          {m.facility_count != null && <><dt>대상 설비</dt><dd>{m.facility_count}기</dd></>}
        </dl>
      ) : <p>자료 없음 · {m.reason ?? "사유 없음"}</p>}
      {m.composition_changed && <p>◆ 설비 구성이 바뀐 달(대상 설비 수 변경)</p>}
    </div>
  );
}

// svg 와 카드를 겹치는 틀. 마우스가 그래프 밖으로 나가면 표시를 지운다(터치는 다시 눌러 닫음).
function ChartFrame({ children, card, onHover }) {
  return (
    <div className="rw-chartwrap" onPointerLeave={(e) => { if (e.pointerType === "mouse") onHover(null); }}>
      {children}
      {card}
    </div>
  );
}

export function TrendBars({ months, ariaLabel, hover = null, onHover = noop }) {
  const H = 210, T = 22, B = 26;
  const plotH = H - T - B;
  const top = niceTop(Math.max(0, ...months.map((m) => m.generation.value ?? 0)) * 1.12);
  const y = (v) => T + plotH - (plotH * v) / top;
  const gw = (W - L - R) / months.length;
  const bw = gw * 0.62;
  const active = hover?.i ?? null;
  return (
    <ChartFrame onHover={onHover}
      card={hover?.src === "bars" && months[active] && <TipCard m={months[active]} i={active} n={months.length} gw={gw} top={T} H={H} main="generation" />}>
      <svg viewBox={`0 0 ${W} ${H}`} className="rw-chart" role="img" aria-label={ariaLabel}>
        <Grid top={top} y={y} steps={4} />
        <Band i={active} gw={gw} y0={4} y1={T + plotH} />
        {months.map((m, i) => {
          const x = L + gw * i + (gw - bw) / 2;
          const last = i === months.length - 1;
          const v = m.available ? m.generation.value : null;
          const on = i === active;
          return (
            <g key={m.month}>
              {v == null
                ? <text x={x + bw / 2} y={T + plotH - 4} textAnchor="middle" className="rw-chart__axis">·</text>
                : <>
                  <rect x={x} y={y(v)} width={bw} height={Math.max(0, T + plotH - y(v))} rx="2"
                    className={on ? "rw-chart__bar--hover" : last ? "rw-chart__bar--cur" : "rw-chart__bar--soft"} />
                  <text x={x + bw / 2} y={y(v) - 6} textAnchor="middle" className={`rw-chart__val rw-chart__val--cur${on ? " rw-chart__val--hover" : ""}`}>{m.generation.display}</text>
                </>}
              <text x={L + gw * i + gw / 2} y={H - 6} textAnchor="middle" className={`rw-chart__axis${on ? " rw-chart__axis--hover" : ""}`}>{xLabel(m)}</text>
            </g>
          );
        })}
        <HitCols n={months.length} gw={gw} H={H} active={active} src="bars" onHover={onHover} />
      </svg>
    </ChartFrame>
  );
}

// 추정 정산액 선. 높이는 만 원 눈금(value ÷ 10,000)으로 그린다. 끊긴 달 앞뒤는 잇지 않는다.
export function TrendLine({ months, ariaLabel, hover = null, onHover = noop }) {
  const H = 200, T = 26, B = 26;
  const plotH = H - T - B;
  const man = months.map((m) => (m.available && m.settlement.value != null ? m.settlement.value / 10000 : null));
  const top = niceTop(Math.max(0, ...man.filter((v) => v != null)) * 1.15);
  const y = (v) => T + plotH - (plotH * v) / top;
  const gw = (W - L - R) / months.length;
  const x = (i) => L + gw * i + gw / 2;
  const active = hover?.i ?? null;
  const runs = [];
  man.forEach((v, i) => {
    if (v == null) return;
    if (i > 0 && man[i - 1] != null) runs[runs.length - 1].push(i);
    else runs.push([i]);
  });
  return (
    <ChartFrame onHover={onHover}
      card={hover?.src === "line" && months[active] && <TipCard m={months[active]} i={active} n={months.length} gw={gw} top={T} H={H} main="settlement" />}>
      <svg viewBox={`0 0 ${W} ${H}`} className="rw-chart" role="img" aria-label={ariaLabel}>
        <Grid top={top} y={y} steps={4} />
        <Band i={active} gw={gw} y0={4} y1={T + plotH} />
        {active != null && <line x1={x(active)} x2={x(active)} y1={T - 4} y2={T + plotH} className="rw-chart__guide" />}
        {runs.map((run) => (
          <g key={run[0]}>
            {run.length > 1 && <path d={`M${x(run[0])},${T + plotH} ${run.map((i) => `L${x(i)},${y(man[i])}`).join(" ")} L${x(run[run.length - 1])},${T + plotH} Z`} className="rw-chart__area" />}
            <polyline points={run.map((i) => `${x(i)},${y(man[i])}`).join(" ")} className="rw-chart__line" />
          </g>
        ))}
        {months.map((m, i) => {
          const last = i === months.length - 1;
          const on = i === active;
          return (
            <g key={m.month}>
              {man[i] != null && (
                <>
                  <circle cx={x(i)} cy={y(man[i])} r={on ? 6 : last ? 4.5 : 3.2}
                    className={on ? "rw-chart__dot rw-chart__dot--hover" : last ? "rw-chart__dot rw-chart__dot--last" : "rw-chart__dot"} />
                  <text x={x(i)} y={y(man[i]) - 9} textAnchor="middle" className={`rw-chart__val rw-chart__val--cur${on ? " rw-chart__val--hover" : ""}`}>{m.settlement.display}</text>
                </>
              )}
              {man[i] == null && <text x={x(i)} y={T + plotH - 4} textAnchor="middle" className="rw-chart__axis">·</text>}
              <text x={x(i)} y={H - 6} textAnchor="middle" className={`rw-chart__axis${on ? " rw-chart__axis--hover" : ""}`}>{xLabel(m)}</text>
            </g>
          );
        })}
        <HitCols n={months.length} gw={gw} H={H} active={active} src="line" onHover={onHover} />
      </svg>
    </ChartFrame>
  );
}
