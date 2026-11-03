import { useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { Sun } from "lucide-react";

import wordmark from "../assets/watt-wordmark-navy.png";
import { DOCS_TABS } from "./docsMenu.js";
import { useAuth } from "../lib/auth.js";
import { useDismiss } from "../lib/hooks.js";

// COM_01 공용 상단바(MAIN v4 light): 워드마크·서비스명 + 메뉴 + 발전 표시(장식 애니메이션) + 자료 상태 + 소속·이름 + 로그아웃.
// 메뉴는 화면이 있는 것만 둔다(시안의 발전소 현황·SMP 현황은 화면이 없어 뺐다).
// 운영보고서는 확정 홈 메뉴에 없어서 보관함 아래 하위 메뉴로 둔다(보관함 화면의 탭과 같다).
// 알림함 미확인 개수 배지는 미확인 개수를 주는 API 가 없어 표시하지 않는다(전체 알림 수를 대신 쓰지 않는다).
const MENU = [
  { to: "/", label: "질문하기", match: (p) => p === "/" || p.startsWith("/questions") },
  { to: "/alarms", label: "알림함", match: (p) => p.startsWith("/alarms") },
  { to: "/docs", label: "보관함", match: (p) => p.startsWith("/docs") || p.startsWith("/reports"), children: DOCS_TABS },
  { to: "/logs", label: "검증로그", match: (p) => p.startsWith("/logs") },
];

export default function TopBar({ data }) {
  const { me, logout } = useAuth();
  const { pathname } = useLocation();
  return (
    <header className="v4-top">
      <Link to="/" className="v4-top__brand" aria-label="WATT 메인으로">
        <img src={wordmark} alt="WATT" height="19" />
        <span className="v4-top__ver">V1</span>
        <span className="v4-vdiv" aria-hidden="true" />
        <span className="v4-top__service">보령 태양광 근거형 질의응답 Agent</span>
      </Link>
      <nav aria-label="서비스 메뉴" className="v4-top__nav">
        {MENU.map((m) => (m.children ? (
          <div key={m.to} className="v4-top__group">
            <Link to={m.to} className={m.match(pathname) ? "is-active" : ""} aria-haspopup="true">
              {m.label}<span className="v4-caret" aria-hidden="true">▾</span>
            </Link>
            <div className="v4-top__sub" role="menu" aria-label={`${m.label} 하위 메뉴`}>
              {m.children.map((c) => <Link key={c.to} to={c.to} role="menuitem" className={c.match(pathname) ? "is-on" : ""}>{c.label}</Link>)}
            </div>
          </div>
        ) : (
          <Link key={m.to} to={m.to} className={m.match(pathname) ? "is-active" : ""} aria-current={m.match(pathname) ? "page" : undefined}>{m.label}</Link>
        )))}
      </nav>
      <div className="v4-top__right">
        <span className="v4-gen" aria-label="발전 중">
          <Sun className="v4-gen__sun" size={15} strokeWidth={2.2} aria-hidden="true" />
          <span className="v4-gen__text">발전 중</span>
          <span className="v4-gen__dot" aria-hidden="true" />
        </span>
        <span className="v4-vdiv" aria-hidden="true" />
        <ModeSelect data={data} />
        <span className="v4-vdiv" aria-hidden="true" />
        {me?.team && <span className="v4-top__team">{me.team}</span>}
        <span className="v4-top__user">{me?.name ?? me?.login_id}</span>
        <button type="button" className="v4-top__logout" onClick={logout}>로그아웃</button>
      </div>
    </header>
  );
}

// 자료 상태 표시. 모드는 서버 설정이라 화면에서 바꾸지 않는다(눌러도 설명만 보인다).
function ModeSelect({ data }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useDismiss(box, open, () => setOpen(false));
  const { status, publicUntil, asOfDate, replayGeneration } = data;
  const label = status === "offline" ? "연결 안 됨" : status === "replay" ? `리플레이 · 기준일 ${asOfDate ?? ""}` : "일반 모드";
  return (
    <div className="h-pop" ref={box}>
      <button type="button" className="v4-mode" aria-expanded={open} aria-haspopup="dialog" onClick={() => setOpen(!open)}>
        <span className={`v4-mode__dot v4-mode__dot--${status}`} aria-hidden="true" />
        {label}
        <span className="v4-caret" aria-hidden="true">{open ? "▴" : "▾"}</span>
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
