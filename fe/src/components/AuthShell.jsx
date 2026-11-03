import { TriangleAlert } from "lucide-react";

import logo from "../assets/watt-logo.png";
import Wordmark from "./Wordmark.jsx";

// 로그인 전 화면(랜딩·로그인·회원가입) 상단바: 워드마크·서비스명만 둔다.
export function AuthTop() {
  return (
    <header className="v4-top">
      <span className="v4-top__brand">
        <Wordmark />
        <span className="v4-top__ver">V1</span>
        <span className="v4-vdiv" aria-hidden="true" />
        <span className="v4-top__service">보령 태양광 근거형 질의응답 Agent</span>
      </span>
    </header>
  );
}

// 로그인·회원가입 공용 틀(11/02 LOGIN 시안): 상단바는 워드마크·서비스명만, 왼쪽 로고·문구, 오른쪽 폼, 아래 하단바.
export default function AuthShell({ children }) {
  return (
    <div className="lg-page">
      <AuthTop />

      <main className="lg-main">
        <section className="lg-hero" aria-label="서비스 소개">
          <img className="lg-hero__logo" src={logo} alt="WATT" />
          <span className="v4-pill-mono">SOLAR DATA Q&amp;A · PoC</span>
          <p className="lg-hero__copy">햇빛이 만든 깨끗한 전력, 그 하루를<br /><b>데이터로 정확하게 기록합니다.</b></p>
        </section>
        <span className="lg-div" aria-hidden="true" />
        {children}
      </main>

      <footer className="v4-foot"><span>WATT V1 · 내부 업무 서비스.</span></footer>
    </div>
  );
}

export function Alert({ children }) {
  return (
    <span className="lg-alert" role="alert"><TriangleAlert size={14} aria-hidden="true" />{children}</span>
  );
}
