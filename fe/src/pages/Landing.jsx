import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import hero from "../assets/landing-hero.jpg";
import { AuthTop } from "../components/AuthShell.jsx";

// 랜딩(11/03 「랜딩 · 이미지 전면」 시안). 로그인 전 첫 화면이고, 「WATT 사용해보기」는 로그인 화면으로 간다.
// 사진은 시안에 들어 있던 합성 이미지다(실제 보령 설비 사진 아님). 숫자 문구는 01 제공 데이터 기준(설비 8기).
// 하늘 애니메이션은 장식이다: 24초에 하루, 사진 속 해를 지우고 캔버스에 해를 그린다. 움직임 줄이기면 낮 장면에서 멈춘다.
const W = 960;
const H = 640;
const HORIZON = 391;
const DAY_MS = 24000;

// 사진 속 원래 해(960×640 기준 305,356 부근 64×34)를 왼쪽 하늘 색으로 덮는다.
function eraseSun(ctx) {
  const strip = ctx.getImageData(305, 356, 64, 34);
  const neighbor = ctx.getImageData(247, 356, 64, 34);
  for (let y = 0; y < 34; y++) {
    for (let x = 0; x < 64; x++) {
      const weight = Math.min(1, Math.max(0, (1 - Math.hypot((x - 34) / 30, (y - 16) / 16)) * 3));
      const o = (y * 64 + x) * 4;
      for (let c = 0; c < 3; c++) strip.data[o + c] += (neighbor.data[o + c] - strip.data[o + c]) * weight;
    }
  }
  ctx.putImageData(strip, 305, 356);
}

function drawSky(ctx, plate, elapsed) {
  const t = Math.min(((elapsed % DAY_MS) / DAY_MS) / 0.9, 1);
  const arc = Math.sin(Math.PI * t);
  const x = W * (0.12 + 0.73 * t);
  const y = HORIZON + 7 - arc * 135;
  const daylight = Math.min(1, arc * 4);
  ctx.drawImage(plate, 0, 0);
  ctx.fillStyle = `rgba(7,19,51,${0.77 - 0.73 * daylight})`;
  ctx.fillRect(0, 0, W, H);
  ctx.fillStyle = `rgba(166,199,235,${0.22 * arc})`;
  ctx.fillRect(0, 0, W, H);
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, 0, W, HORIZON);
  ctx.clip();
  const halo = ctx.createRadialGradient(x, y, 2, x, y, 65);
  halo.addColorStop(0, "rgba(255,247,194,.95)");
  halo.addColorStop(0.12, "rgba(255,202,112,.55)");
  halo.addColorStop(1, "rgba(255,175,78,0)");
  ctx.fillStyle = halo;
  ctx.fillRect(x - 65, y - 65, 130, 130);
  ctx.beginPath();
  ctx.arc(x, y, 6, 0, 2 * Math.PI);
  ctx.fillStyle = "#fff7da";
  ctx.fill();
  ctx.restore();
}

function prefersReducedMotion() {
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export default function Landing() {
  const canvasRef = useRef(null);
  const [running, setRunning] = useState(() => !prefersReducedMotion());
  const runningRef = useRef(running);
  const kickRef = useRef(() => {});

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    let dead = false;
    let raf = 0;
    let last = 0;
    let elapsed = runningRef.current ? 0 : 6500;
    let plate = null;

    const frame = (now) => {
      if (dead || !plate) return;
      if (runningRef.current && last) elapsed += Math.min(now - last, 100);
      last = now;
      drawSky(canvas.getContext("2d"), plate, elapsed);
      if (runningRef.current) raf = requestAnimationFrame(frame);
    };
    kickRef.current = () => {
      last = 0;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(frame);
    };

    const img = new Image();
    img.onload = () => {
      if (dead) return;
      canvas.width = W;
      canvas.height = H;
      plate = document.createElement("canvas");
      plate.width = W;
      plate.height = H;
      const base = plate.getContext("2d");
      base.drawImage(img, 0, 0, W, H);
      try {
        eraseSun(base);
      } catch {
        // 픽셀을 읽을 수 없으면 사진 속 해를 그대로 둔다.
      }
      raf = requestAnimationFrame(frame);
    };
    img.src = hero;
    return () => {
      dead = true;
      cancelAnimationFrame(raf);
    };
  }, []);

  const toggle = () => {
    const next = !running;
    runningRef.current = next;
    setRunning(next);
    if (next) kickRef.current();
  };

  return (
    <div className="ld-page">
      <AuthTop />
      <section className="ld-hero">
        <img className="ld-hero__photo" src={hero} alt="서해안의 석양과 푸른 태양광 패널을 담은 사진 합성 이미지" />
        <canvas ref={canvasRef} className="ld-hero__sky" aria-label="서해안 태양광 설비 위로 해가 뜨고 지는 하루" />
        <div className="ld-hero__shade" aria-hidden="true" />
        <button type="button" className="ld-motion" onClick={toggle} aria-label={running ? "애니메이션 일시정지" : "애니메이션 재생"}>
          {running ? "Ⅱ 일시정지" : "▷ 재생"}
        </button>
        <div className="ld-copy">
          <div className="ld-copy__eyebrow">SOLAR DATA Q&amp;A · BORYEONG, KOREA</div>
          <h1>보령의 햇빛을<br /><span>근거 있는 숫자</span>로.</h1>
          <p>충남 보령 서해안 태양광 설비 8기의 발전량, 기상, 전력시장가격(SMP)을 질문 하나로 확인합니다. 숫자는 코드가 계산하고, 모든 숫자에 출처 행이 붙습니다.</p>
          <Link className="ld-cta" to="/login">WATT 사용해보기<span aria-hidden="true">→</span></Link>
        </div>
      </section>
    </div>
  );
}
