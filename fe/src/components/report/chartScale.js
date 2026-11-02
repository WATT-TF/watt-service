// 그래프 눈금. 칸 수(steps)가 깔끔한 수가 되도록 위 끝을 고른다(예: 0·10·20·30·40·50).
// BE 전달 자료 design/render_sample.py nice() 와 같은 규칙이다. 값 라벨은 늘 본문 JSON 의 display 를 쓴다.
export function niceTop(x, steps = 4) {
  if (!(x > 0)) return 1;
  const step = x / steps;
  const p = 10 ** Math.floor(Math.log10(step));
  return steps * [1, 2, 2.5, 3, 4, 5, 6, 8, 10].map((m) => m * p).find((v) => v >= step);
}

export const tick = (v) => (Math.abs(v - Math.round(v)) < 1e-9 ? v.toLocaleString("en-US") : v.toLocaleString("en-US", { maximumFractionDigits: 1 }));
