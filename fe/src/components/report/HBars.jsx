// 가로 묶음 막대(시안 ⑤ 본부별 월간 발전량 비교). 같은 축에 당월(파랑)·전월(연파랑). 라벨은 display 그대로.
import { niceTop, tick } from "./chartScale.js";

export default function HBars({ rows, unit, ariaLabel }) {
  const W = 620, L = 82, R = 70, T = 10, rowH = 84, B = 30;
  const H = T + rows.length * rowH + B;
  const vals = rows.flatMap((r) => [r.cur?.value, r.prev?.value]).filter((v) => v != null);
  const top = niceTop(Math.max(0, ...vals) * 1.05, 6);
  const x = (v) => L + ((W - L - R) * v) / top;
  const bh = 22;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rw-chart" role="img" aria-label={ariaLabel}>
      {Array.from({ length: 7 }, (_, k) => {
        const v = (top * k) / 6;
        return (
          <g key={k}>
            <line x1={x(v)} x2={x(v)} y1={T} y2={H - B} className="rw-chart__grid" />
            <text x={x(v)} y={H - 10} textAnchor="middle" className="rw-chart__axis">{tick(v)}</text>
          </g>
        );
      })}
      <text x={W - 4} y={H - 10} textAnchor="end" className="rw-chart__axis">{unit}</text>
      {rows.map((r, i) => {
        const y0 = T + i * rowH + 14;
        return (
          <g key={r.label}>
            <text x={L - 12} y={y0 + bh + 4} textAnchor="end" className="rw-chart__cat">{r.label}</text>
            {[["cur", r.cur], ["prev", r.prev]].map(([kind, n], j) => {
              const y = y0 + j * (bh + 6);
              if (n?.value == null) return <text key={kind} x={L + 6} y={y + bh - 6} className="rw-chart__axis">{n?.display ?? "—"}</text>;
              return (
                <g key={kind}>
                  <rect x={L} y={y} width={Math.max(0, x(n.value) - L)} height={bh} rx="2" className={kind === "cur" ? "rw-chart__bar--cur" : "rw-chart__bar--soft"} />
                  <text x={x(n.value) + 8} y={y + bh - 6} className="rw-chart__val">{n.display}</text>
                </g>
              );
            })}
          </g>
        );
      })}
    </svg>
  );
}
