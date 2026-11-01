// 06 스키마 chart({ type: line|bar|scatter, x, y[], title?, data[] })를 그대로 그린다. 값은 data 에 있는 것만 쓴다.
const COLORS = ["var(--poc-chart-1)", "var(--poc-chart-2)", "var(--poc-chart-3)", "var(--poc-chart-4)"];
const W = 720, H = 240, P = { l: 56, r: 12, t: 12, b: 32 };

export default function ChartView({ chart }) {
  const { type, x, y = [], title, data = [] } = chart ?? {};
  const vals = data.flatMap((d) => y.map((k) => Number(d[k]))).filter(Number.isFinite);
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
            <line x1={P.l} x2={W - P.r} y1={py(t)} y2={py(t)} stroke="var(--poc-chart-grid)" />
            <text x={P.l - 6} y={py(t) + 4} textAnchor="end" fontSize="11" fill="var(--poc-ink-muted)">{Number(t.toPrecision(4)).toLocaleString("ko-KR")}</text>
          </g>
        ))}
        {y.map((k, s) => {
          const color = COLORS[s % COLORS.length];
          const pts = data.map((d, i) => [px(i), Number(d[k])]).filter(([, v]) => Number.isFinite(v));
          if (type === "bar") {
            return pts.map(([cx, v], i) => (
              <rect key={`${k}${i}`} x={cx - (barW * y.length) / 2 + s * barW} y={py(Math.max(v, 0))} width={barW} height={Math.abs(py(v) - py(0))} fill={color} />
            ));
          }
          if (type === "scatter") return pts.map(([cx, v], i) => <circle key={`${k}${i}`} cx={cx} cy={py(v)} r="3.5" fill={color} />);
          return <path key={k} d={pts.map(([cx, v], i) => `${i ? "L" : "M"}${cx.toFixed(1)},${py(v).toFixed(1)}`).join(" ")} fill="none" stroke={color} strokeWidth="2" />;
        })}
        <text x={P.l} y={H - 8} fontSize="11" fill="var(--poc-ink-muted)">{String(data[0][x] ?? "")}</text>
        <text x={W - P.r} y={H - 8} textAnchor="end" fontSize="11" fill="var(--poc-ink-muted)">{String(data[n - 1][x] ?? "")}</text>
      </svg>
      <p className="poc-caption poc-muted" style={{ margin: 0 }}>
        {y.map((k, s) => <span key={k} style={{ marginRight: "var(--poc-space-3)" }}><span style={{ color: COLORS[s % COLORS.length], fontWeight: 700 }}>■</span> {k}</span>)}
        · 가로축 {x}
      </p>
    </figure>
  );
}
