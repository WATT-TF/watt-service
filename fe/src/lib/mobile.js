import { useEffect, useState } from "react";

// 휴대폰 화면(767px 이하)에서는 모바일 화면 틀(짧은 상단바 · 하단 탭바 · 카드 목록 · 바텀시트)을 쓴다.
// CSS(m-mobile.css)의 @media (max-width: 767px)와 같은 기준이다.
export const MOBILE_QUERY = "(max-width: 767px)";

const query = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia(MOBILE_QUERY) : null);

export function useIsMobile() {
  const [mobile, setMobile] = useState(() => query()?.matches ?? false);
  useEffect(() => {
    const mq = query();
    if (!mq) return undefined;
    const onChange = () => setMobile(mq.matches);
    onChange();
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return mobile;
}

// 운영보고서 "PC 화면으로 보기": 화면 폭을 PC 기준(1280px)으로 바꿔 지금 PC 보고서를 그대로 연다(손가락으로 확대해 읽음).
// 보고서 화면을 벗어나면 App 이 끈다. 새로고침해도 남게 sessionStorage 에 둔다(못 쓰면 이번 화면에서만).
const PC_WIDTH = 1280;
const DEVICE_VIEWPORT = "width=device-width, initial-scale=1.0, viewport-fit=cover";
const KEY = "watt_pc_view";

function readPcView() {
  try { return sessionStorage.getItem(KEY) === "1"; } catch { return false; }
}

function applyViewport(on) {
  const meta = document.querySelector('meta[name="viewport"]');
  if (meta) meta.setAttribute("content", on ? `width=${PC_WIDTH}` : DEVICE_VIEWPORT);
}

let pcView = readPcView();
const listeners = new Set();
if (typeof document !== "undefined" && pcView) applyViewport(true);

export function setPcView(on) {
  if (on === pcView) return;
  pcView = on;
  try { if (on) sessionStorage.setItem(KEY, "1"); else sessionStorage.removeItem(KEY); } catch { /* 저장 못 하면 이번 화면에서만 */ }
  applyViewport(on);
  listeners.forEach((fn) => fn(on));
}

export function usePcView() {
  const [on, setOn] = useState(pcView);
  useEffect(() => {
    listeners.add(setOn);
    setOn(pcView);
    return () => listeners.delete(setOn);
  }, []);
  return on;
}
