import { Archive, Bell, ChartLine, ListChecks, MessagesSquare, Smartphone, UserRound } from "lucide-react";
import { useCallback, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import BottomSheet from "./BottomSheet.jsx";
import mark from "../assets/watt-mark.png";
import { useAuth } from "../lib/auth.js";
import { setPcView } from "../lib/mobile.js";

// 휴대폰 화면 틀: 짧은 상단바(로고 마크 · 자료 상태 · 메뉴. WATT 글자는 메인 질문창 위) + 하단 탭바 5개(질문 · SMP · 알림 · 보관함 · 검증로그).
// 소속·이름·모드 설명·로그아웃은 메뉴(바텀시트) 안에 둔다. 탭바는 글자를 입력하는 동안 CSS 가 숨긴다(키보드 위 공간 확보).
// 알림 미확인 개수 배지는 PC 상단바와 같이 두지 않는다(미확인 개수를 주는 API 가 없음).
const TABS = [
  { to: "/", label: "질문", Icon: MessagesSquare, match: (p) => p === "/" || p.startsWith("/questions") },
  { to: "/smp", label: "SMP 현황", Icon: ChartLine, match: (p) => p.startsWith("/smp") },
  { to: "/alarms", label: "알림", Icon: Bell, match: (p) => p.startsWith("/alarms") },
  { to: "/docs", label: "보관함", Icon: Archive, match: (p) => p.startsWith("/docs") || p.startsWith("/reports") },
  { to: "/logs", label: "검증로그", Icon: ListChecks, match: (p) => p.startsWith("/logs") },
];

function statusText({ status, asOfDate }) {
  if (status === "offline") return "연결 안 됨";
  if (status === "replay") return `리플레이 ${asOfDate ? asOfDate.slice(5) : ""}`.trim();
  return "일반 모드";
}

export function MobileTopBar({ data }) {
  const { me, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const { status, publicUntil, asOfDate, replayGeneration } = data;
  return (
    <header className="m-top">
      <Link to="/" className="m-top__brand" aria-label="WATT 메인으로">
        <img className="m-top__mark" src={mark} alt="" width="34" height="36" />
        <span className="v4-top__ver">V1</span>
      </Link>
      <span className={`m-top__status m-top__status--${status}`}>
        <span className="m-top__dot" aria-hidden="true" />{statusText(data)}
      </span>
      <button type="button" className="m-top__menu" aria-label="메뉴" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <UserRound size={22} aria-hidden="true" />
      </button>
      {open && (
        <BottomSheet title="메뉴" onClose={close}>
          <div className="m-menu">
            <div className="m-menu__who">
              <strong>{me?.name ?? me?.login_id}</strong>
              {me?.team && <span>{me.team}</span>}
            </div>
            <dl className="m-menu__kv">
              <div><dt>모드</dt><dd>{status === "replay" ? "리플레이(모의 수집)" : status === "offline" ? "서버 응답 없음" : "일반"}</dd></div>
              {asOfDate && <div><dt>기준일</dt><dd>{asOfDate}</dd></div>}
              <div><dt>자료 기준</dt><dd>{publicUntil}까지</dd></div>
              {replayGeneration != null && <div><dt>리플레이 세대</dt><dd>{replayGeneration}</dd></div>}
            </dl>
            <p className="m-menu__note">모드는 서버 설정이에요. 화면에서 바꾸지 않아요.</p>
            <button type="button" className="m-menu__logout" onClick={() => { close(); logout(); }}>로그아웃</button>
          </div>
        </BottomSheet>
      )}
    </header>
  );
}

export function MobileTabBar() {
  const { pathname } = useLocation();
  return (
    <nav className="m-tabbar" aria-label="서비스 메뉴">
      {TABS.map((t) => {
        const { to, label, Icon } = t;
        const on = t.match(pathname);
        return (
          <Link key={to} to={to} className={on ? "is-on" : ""} aria-current={on ? "page" : undefined} aria-label={label} title={label}>
            <Icon size={24} strokeWidth={on ? 2.4 : 2} aria-hidden="true" />
          </Link>
        );
      })}
    </nav>
  );
}

// PC 화면으로 보는 중(보고서): 휴대폰 화면으로 돌아가는 버튼을 화면 아래에 띄운다
export function PcViewReturn() {
  return (
    <button type="button" className="m-pcreturn" onClick={() => setPcView(false)}>
      <Smartphone size={18} aria-hidden="true" />휴대폰 화면으로
    </button>
  );
}
