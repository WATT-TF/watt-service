// 06 스키마 chart({ type: line|bar|scatter, x, y[], title?, data[] })를 그대로 그린다. 값은 data 에 있는 것만 쓴다.
// 키트 청록 대신 새 색. null·빈 값은 0으로 그리지 않고 빼며, 선은 결측에서 끊는다.
const COLORS = ["var(--w-chart)", "var(--w-series-2)", "var(--w-series-3)", "var(--w-text-muted)"];
const num = (v) => (v == null || v === "" ? NaN : Number(v));
const W = 720, H = 240, P = { l: 56, r: 12, t: 12, b: 32 };

export default function ChartView({ chart }) {
  const { type, x, y = [], title, data = [] } = chart ?? {};
  const vals = data.flatMap((d) => y.map((k) => num(d[k]))).filter(Number.isFinite);
  if (!data.length || !vals.length) return null;

  const lo = Math.min(0, ...vals), hi = Math.max(...vals);
  const n = data.length;
  const band = (W - P.l - P.r) / n;
  const px = (i) => (type === "bar" ? P.l + band * (i + 0.5) : P.l + (i * (W - P.l - P.r)) / Math.max(n - 1, 1));
  const py = (v) => P.t + ((hi - v) * (H - P.t - P.b)) / (hi - lo || 1);
  const barW = Math.max(2, (band * 0.8) / y.length);

  return (
    <figure style={{ margin: 0, display: "grid", gap: "var(--poc-space-2)" }}>
      {title && <figcaption className="poc-label">{title}</figcaption>}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title || `${x}별 ${y.join(", ")}`} style={{ width: "100%", height: "auto" }}>
        {[lo, (lo + hi) / 2, hi].map((t) => (
          <g key={t}>
            <line x1={P.l} x2={W - P.r} y1={py(t)} y2={py(t)} stroke="var(--w-chart-grid)" />
            <text x={P.l - 6} y={py(t) + 4} textAnchor="end" style={{ fontSize: "var(--fs-caption)" }} fill="var(--w-text-muted)">{Number(t.toPrecision(4)).toLocaleString("ko-KR")}</text>
          </g>
        ))}
        {y.map((k, s) => {
          const color = COLORS[s % COLORS.length];
          const all = data.map((d, i) => [px(i), num(d[k])]);
          const pts = all.filter(([, v]) => Number.isFinite(v));
          if (type === "bar") {
            return pts.map(([cx, v], i) => (
              <rect key={`${k}${i}`} x={cx - (barW * y.length) / 2 + s * barW} y={py(Math.max(v, 0))} width={barW} height={Math.abs(py(v) - py(0))} fill={color} />
            ));
          }
          if (type === "scatter") return pts.map(([cx, v], i) => <circle key={`${k}${i}`} cx={cx} cy={py(v)} r="3.5" fill={color} />);
          const d = all.map(([cx, v], i) => (Number.isFinite(v) ? `${i && Number.isFinite(all[i - 1][1]) ? "L" : "M"}${cx.toFixed(1)},${py(v).toFixed(1)}` : "")).join(" ");
          return <path key={k} d={d} fill="none" stroke={color} strokeWidth="2" />;
        })}
        <text x={P.l} y={H - 8} style={{ fontSize: "var(--fs-caption)" }} fill="var(--w-text-muted)">{String(data[0][x] ?? "")}</text>
        <text x={W - P.r} y={H - 8} textAnchor="end" style={{ fontSize: "var(--fs-caption)" }} fill="var(--w-text-muted)">{String(data[n - 1][x] ?? "")}</text>
      </svg>
      <p className="poc-caption poc-muted" style={{ margin: 0 }}>
        {y.map((k, s) => <span key={k} style={{ marginRight: "var(--poc-space-3)" }}><span style={{ color: COLORS[s % COLORS.length], fontWeight: 700 }}>■</span> {k}</span>)}
        · 가로축 {x}
      </p>
    </figure>
  );
}
