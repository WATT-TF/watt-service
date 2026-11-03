// 햇살이 패널에 닿고 전기가 오른쪽으로 흐르는 작은 그림(11/02 시안 코드). 홈 '자료 한눈에 보기' 제목 줄 오른쪽 끝·답변 기다리는 줄(둘 다 inline).
// 뜻을 전하지 않는 장식이라 화면 읽기에서 숨기고, 움직임 줄이기 설정이면 멈춘다(v4-main.css).
export default function SolarMotion({ inline = false }) {
  return (
    <div className={`v4-solar${inline ? " v4-solar--inline" : ""}`} aria-hidden="true">
      <svg viewBox="0 0 74 45" fill="none">
        <g stroke="#EDAE37" strokeLinecap="round">
          <circle cx="12" cy="9" r="3" fill="#FFE4A0" />
          <path d="M12 2v2m0 10v2M5 9h2m10 0h2M7 4l1.5 1.5m7 7L17 14M7 14l1.5-1.5m7-7L17 4" />
          <path className="v4-solar__light" d="m17 16 3 4m2-7 3 4" />
        </g>
        <path d="M29 32v6m-9 0h19" stroke="#94A9C2" strokeWidth="1.5" strokeLinecap="round" />
        <path d="M18 21h31l-4 12H14z" fill="#2379D7" stroke="#1168BF" strokeLinejoin="round" />
        <path d="m26 21-4 12m12-12-4 12m12-12-4 12M16 27h31" stroke="#A6D8FF" strokeWidth=".8" />
        <path d="M49 27h12l4-4h4" stroke="#B5D8F8" />
        <path className="v4-solar__current" d="M49 27h12l4-4h4" stroke="#0785FA" strokeWidth="2" strokeLinecap="round" />
      </svg>
    </div>
  );
}
