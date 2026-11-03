// 메인 SMP 카드의 24시간 선 그래프(MAIN v4). 값은 응답 그대로 그리고, null 은 0으로 그리지 않고 선을 끊는다.
// 시간은 정산시간(구간이 끝나는 시각, README 37행). 음영은 주간평균에 들어가는 07~18시 칸.
// 최고점 점·값은 응답의 max(값·시각)를 쓴다. 세로 범위만 화면에 맞춰 10 단위로 넓힌다(시안: 80~150).
const W = 920;
const H = 150;
const x = (hour) => ((hour - 1) / 23) * W;

export default function SmpSpark({ hourly = [], max, label }) {
  const vals = hourly.map((h) => h.value).filter((v) => typeof v === "number" && Number.isFinite(v));
  if (!vals.length) return <p className="v4-ink-3 v4-fs-12">시간별 값이 없어요.</p>;

  const top = Math.max(...vals);
  const bottom = Math.min(...vals);
  const span = top - bottom || 10;
  const lo = Math.floor((bottom - span * 0.5) / 10) * 10;
  const hi = Math.ceil((top + span * 0.9) / 10) * 10;
  const y = (v) => H - 1 - ((v - lo) / (hi - lo)) * (H - 2);

  const segments = [];
  let seg = [];
  for (const h of hourly) {
    if (typeof h.value === "number" && Number.isFinite(h.value)) seg.push(h);
    else if (seg.length) { segments.push(seg); seg = []; }
  }
  if (seg.length) segments.push(seg);

  const peakHour = max?.hours?.[0];
  const peak = typeof max?.value === "number" && peakHour ? { left: `${((peakHour - 1) / 23) * 100}%`, top: `${(y(max.value) / H) * 96}px` } : null;

  return (
    <>
      <div className="v4-chart">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={label}>
          <rect x={x(7)} y="0" width={x(18) - x(7)} height={H} fill="var(--v4-primary-weak-2)" />
          <line x1="0" y1={H - 1} x2={W} y2={H - 1} stroke="var(--v4-line)" />
          {segments.map((s) => (
            <polyline key={s[0].hour} points={s.map((h) => `${x(h.hour).toFixed(1)},${y(h.value).toFixed(1)}`).join(" ")}
              fill="none" stroke="var(--v4-ink)" strokeWidth="2.5" vectorEffect="non-scaling-stroke" />
          ))}
        </svg>
        {peak && (
          <>
            <span className="v4-chart__dot" style={peak} aria-hidden="true" />
            <span className="v4-chart__dotlabel" style={peak} aria-hidden="true">{max.value.toFixed(2)}</span>
          </>
        )}
      </div>
      <div className="v4-chart__axis" aria-hidden="true">
        <span>01시</span><span className="v4-is-primary">07</span><span>12</span><span className="v4-is-primary">18</span><span>24시</span>
      </div>
    </>
  );
}
