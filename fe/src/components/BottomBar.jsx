// COM_02 공용 하단바: "자료 기준 [날짜] [· 모의 수집]" 한 줄
export default function BottomBar({ publicUntil = "2026-08-31", replay = false }) {
  return (
    <footer className="poc-caption poc-muted" style={{ padding: "var(--poc-space-4)", textAlign: "center", borderTop: "1px solid var(--poc-line)", background: "var(--poc-surface-raised)" }}>
      자료 기준 {publicUntil}
      {replay && <span style={{ color: "var(--poc-accent)", fontWeight: 700 }}> · 모의 수집</span>}
    </footer>
  );
}
