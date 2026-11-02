// COM_02 공용 하단바(MAIN v4 light): 서비스 안내 · 추정 안내(11 가이드라인 3절) · 자료 기준일과 모드.
// 자료 기준일은 be data_basis.as_of_date(전일 = 그 전날 = 공개 상한). 아직 못 받았으면 공개 상한을 보인다.
export default function BottomBar({ asOfDate = null, publicUntil = "2026-08-31", replay = false }) {
  return (
    <footer className="v4-foot">
      <span>WATT V1 · 내부망 전용 업무 서비스 · 추정값은 실제 정산·판정 결과와 다를 수 있습니다.</span>
      <span className="v4-foot__basis">
        {asOfDate ? `자료 기준 ${asOfDate}` : `자료 ~${publicUntil}`} · {replay ? "리플레이" : "일반 모드"}
      </span>
    </footer>
  );
}
