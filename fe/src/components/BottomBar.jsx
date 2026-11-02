// COM_02 공용 하단바(11/01 채택 화면 바닥): 서비스명 · 자료 기준 · 분석 범위와 추정 안내.
// 서비스명은 v2.1 9-3 #8 확정 문구(제품 오인을 피함), "추정 정산액은 실제 정산과 다름"은 11 가이드라인 3절.
export default function BottomBar({ publicUntil = "2026-08-31", replay = false }) {
  return (
    <footer className="w-bottom">
      <span>WATT? · 보령 태양광 근거형 질의응답 PoC</span>
      <strong>자료 기준 ~{publicUntil} · {replay ? "리플레이" : "일반"}</strong>
      <span>과거 일별 데이터 분석 · 추정 정산액은 실제 정산과 다름</span>
    </footer>
  );
}
