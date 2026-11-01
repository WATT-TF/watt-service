import { ChevronDown, ChevronUp } from "lucide-react";
import { useRef, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";

import { useAuth } from "../lib/auth.js";
import { useDismiss } from "../lib/hooks.js";

// COM_01 공용 상단바: 과제명 글자(로고·제품명 없음) + 메뉴 + 자료 상태 + 로그아웃
const MENU = [
  { to: "/", label: "질문하기", match: (p) => p === "/" || p.startsWith("/questions") },
  { to: "/alarms", label: "알림" },
  { to: "/reports", label: "운영보고서" },
  { to: "/docs", label: "보관함" },
  { to: "/logs", label: "검증로그" },
];

export default function TopBar({ data }) {
  const { logout } = useAuth();
  const { pathname } = useLocation();
  return (
    <header className="w-top">
      <Link to="/" className="w-top__name">보령 태양광 근거형 질의응답 PoC</Link>
      <nav aria-label="서비스 메뉴" className="w-top__nav">
        {MENU.map((m) => (
          <NavLink key={m.to} to={m.to} end={m.to === "/"}
            className={({ isActive }) => `w-top__menu${(m.match ? m.match(pathname) : isActive) ? " is-active" : ""}`}>
            {m.label}
          </NavLink>
        ))}
      </nav>
      <div className="w-top__right">
        <StatusPill data={data} />
        <span className="w-top__sep" aria-hidden="true" />
        <button type="button" className="w-top__logout" onClick={logout}>로그아웃</button>
      </div>
    </header>
  );
}

// 자료 상태 표시. 모드는 서버 설정이라 화면에서 바꾸지 않는다(눌러도 설명만 보인다).
function StatusPill({ data }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useDismiss(box, open, () => setOpen(false));
  const { status, publicUntil, asOfDate, replayGeneration } = data;
  const label = status === "offline" ? "연결 안 됨" : status === "replay" ? `리플레이 · 기준일 ${asOfDate ?? ""}` : "일반 모드";
  return (
    <div className="h-pop" ref={box}>
      <button type="button" className="w-pill" aria-expanded={open} aria-haspopup="dialog" onClick={() => setOpen(!open)}>
        <span className={`w-dot w-dot--${status}`} aria-hidden="true" />
        {label}
        {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
      </button>
      {open && (
        <div className="h-panel h-panel--status" role="dialog" aria-label="자료 상태">
          <dl className="w-status">
            <dt>모드</dt><dd>{status === "replay" ? "리플레이(모의 수집)" : status === "offline" ? "서버 응답 없음" : "일반"}</dd>
            {asOfDate && <><dt>기준일</dt><dd>{asOfDate}</dd></>}
            <dt>자료 기준</dt><dd>{publicUntil}까지</dd>
            {replayGeneration != null && <><dt>리플레이 세대</dt><dd>{replayGeneration}</dd></>}
          </dl>
          <p className="h-muted">모드는 서버 설정이에요. 화면에서 바꾸지 않아요.</p>
        </div>
      )}
    </div>
  );
}
