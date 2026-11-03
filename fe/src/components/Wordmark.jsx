import w1 from "../assets/watt-wordmark-navy-19.png";
import w2 from "../assets/watt-wordmark-navy-38.png";
import w3 from "../assets/watt-wordmark-navy-57.png";

// 상단바 워드마크(높이 19px). 원본(695×154)을 브라우저가 1/8로 줄이면 글자 끝이 거칠어져서,
// 화면 배율별로 미리 줄여 둔 파일(watt-wordmark-navy.png 를 Lanczos 로 축소)을 고르게 한다.
export default function Wordmark() {
  return <img src={w2} srcSet={`${w1} 1x, ${w2} 2x, ${w3} 3x`} alt="WATT" width="86" height="19" />;
}
