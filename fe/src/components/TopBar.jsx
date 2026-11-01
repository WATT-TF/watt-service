import { Link, NavLink } from "react-router-dom";

import { useAuth } from "../lib/auth.js";

// COM_01 공용 상단바: 과제명 글자(로고·제품명 없음) + 메뉴 + 로그아웃 + 데이터 상태 점
const MENU = [
  { to: "/questions", label: "질문하기" },
  { to: "/docs", label: "보관함" },
  { to: "/logs", label: "검증로그" },
];

const STATUS = {
  normal: { label: "일반", color: "var(--poc-success)" },
  replay: { label: "리플레이(모의 수집)", color: "var(--poc-accent)" },
  offline: { label: "연결 안 됨", color: "var(--poc-danger)" },
};

export default function TopBar({ dataStatus = "normal" }) {
  const { logout } = useAuth();
  const status = STATUS[dataStatus];
  return (
    <header className="poc-header">
      <div style={{ display: "flex", alignItems: "center", gap: "var(--poc-space-6)" }}>
        <Link to="/" className="poc-header__name" style={{ color: "inherit", textDecoration: "none", fontWeight: 700 }}>
          보령 태양광 근거형 질의응답 PoC
        </Link>
        <nav aria-label="서비스 메뉴" style={{ display: "flex", gap: "var(--poc-space-4)" }}>
          {MENU.map((m) => (
            <NavLink key={m.to} to={m.to} className={({ isActive }) => `poc-btn poc-btn--ghost poc-btn--sm top-menu${isActive ? " is-active" : ""}`}>
              {m.label}
            </NavLink>
          ))}
        </nav>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: "var(--poc-space-3)" }}>
        <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={logout}>
          로그아웃
        </button>
        <span role="img" aria-label={`데이터 상태: ${status.label}`} title={`데이터 상태: ${status.label}`}
          style={{ width: 12, height: 12, borderRadius: "50%", background: status.color, display: "inline-block" }} />
      </div>
    </header>
  );
}
