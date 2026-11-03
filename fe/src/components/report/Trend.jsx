// 보고서 증감 표시: ▲ 증가 = 빨강, ▼ 감소 = 파랑(국내 표기). 0·비교 불가는 화살표·색 없음.
// children 이 없으면 화살표만 보인다(주간 "전주 18.31% ▼").
export default function Trend({ change, children }) {
  const v = change?.value;
  const dir = v > 0 ? "up" : v < 0 ? "down" : null;
  if (!dir) return children ?? null;
  const mark = dir === "up" ? "▲" : "▼";
  return <span className={`rw-trend rw-trend--${dir}`}>{children == null ? mark : <>{mark} {children}</>}</span>;
}
