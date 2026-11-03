// 묶음 막대(이번 기간 파랑 · 비교 기간 회색). 막대 높이만 값으로 정하고, 라벨은 본문 JSON 의 display 를 그대로 쓴다.
// 값이 없는 칸(비교 불가 등)은 막대 없이 "·"만 둔다. 차트 라이브러리 없이 SVG(BE 전달 자료 design/render_sample.py 와 같은 눈금 규칙).
import { niceTop, tick } from "./chartScale.js";

export default function BarCompare({ rows, ariaLabel }) {
  const W = 900, H = 236, L = 40, R = 8, T = 22, B = 28;
  const vals = rows.flatMap((r) => [r.cur?.value, r.prev?.value]).filter((v) => v != null);
  const top = niceTop(Math.max(0, ...vals) * 1.12);
  const plotH = H - T - B;
  const gw = (W - L - R) / rows.length;
  const bw = gw * 0.36;
  const y = (v) => T + plotH - (plotH * v) / top;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rw-chart" role="img" aria-label={ariaLabel}>
      {[0, 1, 2, 3, 4].map((k) => {
        const v = (top * (4 - k)) / 4;
        return (
          <g key={k}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="rw-chart__grid" />
            <text x={L - 8} y={y(v) + 4} textAnchor="end" className="rw-chart__axis">{tick(v)}</text>
          </g>
        );
      })}
      {rows.map((r, i) => {
        const x0 = L + gw * i + (gw - bw * 2 - 6) / 2;
        return (
          <g key={r.label}>
            {[["cur", r.cur], ["prev", r.prev]].map(([kind, n], j) => {
              const x = x0 + j * (bw + 6);
              if (n?.value == null) return <text key={kind} x={x + bw / 2} y={T + plotH - 4} textAnchor="middle" className="rw-chart__axis">·</text>;
              return (
                <g key={kind}>
                  <rect x={x} y={y(n.value)} width={bw} height={Math.max(0, T + plotH - y(n.value))} rx="2" className={`rw-chart__bar rw-chart__bar--${kind}`} />
                  <text x={x + bw / 2} y={y(n.value) - 6} textAnchor="middle" className={`rw-chart__val rw-chart__val--${kind}`}>{n.display}</text>
                </g>
              );
            })}
            <text x={L + gw * i + gw / 2} y={H - 8} textAnchor="middle" className="rw-chart__axis">{r.label}</text>
          </g>
        );
      })}
    </svg>
  );
}
