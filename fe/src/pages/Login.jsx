import { Eye, EyeOff, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.js";
import logo from "../assets/watt-logo.png";
import wordmark from "../assets/watt-wordmark-navy.png";
import { safeNext, useAuth } from "../lib/auth.js";

// LOGIN(11/02 시안): 상단바는 워드마크·서비스명만, 왼쪽 로고·문구, 오른쪽 로그인 폼, 아래 하단바. 계정은 관리자가 만든다.
// 버튼은 늘 파랑이고, 칸이 비면 보내지 않고 빈 칸으로 옮긴다. 잠김(429)·보내는 중에만 누를 수 없다.
export default function Login() {
  const { status, expired, login } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const next = safeNext(params.get("next"));

  const [loginId, setLoginId] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null); // wrong | server | null
  const [lockedUntil, setLockedUntil] = useState(0);
  const [now, setNow] = useState(Date.now());
  const idRef = useRef(null);
  const pwRef = useRef(null);

  const lockLeft = Math.max(0, Math.ceil((lockedUntil - now) / 1000));
  useEffect(() => {
    if (!lockedUntil) return undefined;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [lockedUntil]);

  if (status === "in" && !busy) return <Navigate to={next} replace />;

  const blocked = busy || lockLeft > 0;

  async function submit(event) {
    event.preventDefault();
    if (blocked) return;
    if (!loginId.trim()) { idRef.current?.focus(); return; }
    if (!password) { pwRef.current?.focus(); return; }
    setBusy(true);
    setError(null);
    try {
      await login(loginId.trim(), password);
      navigate(next, { replace: true });
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && e.status === 401) {
        setError("wrong");
        setPassword("");
      } else if (e instanceof ApiError && e.status === 429) {
        setLockedUntil(Date.now() + (Number(e.detail?.retry_after_s) || 60) * 1000);
        setNow(Date.now());
      } else {
        setError("server");
      }
    }
  }

  return (
    <div className="lg-page">
      <header className="v4-top">
        <span className="v4-top__brand">
          <img src={wordmark} alt="WATT" height="19" />
          <span className="v4-top__ver">V1</span>
          <span className="v4-vdiv" aria-hidden="true" />
          <span className="v4-top__service">보령 태양광 근거형 질의응답</span>
        </span>
      </header>

      <main className="lg-main">
        <section className="lg-hero" aria-label="서비스 소개">
          <img className="lg-hero__logo" src={logo} alt="WATT" />
          <span className="v4-pill-mono">SOLAR DATA Q&amp;A · PoC</span>
          <p className="lg-hero__copy">햇빛이 만든 깨끗한 전력, 그 하루를<br /><b>데이터로 정확하게 기록합니다.</b></p>
        </section>
        <span className="lg-div" aria-hidden="true" />

        <form className="lg-form" onSubmit={submit} noValidate>
          {expired && <p className="lg-note" role="status">로그인이 만료되었습니다. 다시 로그인해 주세요</p>}
          <div className="lg-form__head">
            <h1>로그인</h1>
            <p>업무 계정으로 로그인하세요.</p>
          </div>

          <label className="lg-field">
            <span>아이디</span>
            <input ref={idRef} className="lg-input" value={loginId} onChange={(e) => setLoginId(e.target.value)} disabled={busy}
              autoComplete="username" autoFocus placeholder="아이디를 입력하세요." aria-required="true" />
          </label>

          <div className="lg-field">
            <label htmlFor="login-password">비밀번호</label>
            <div className="lg-pw">
              <input ref={pwRef} id="login-password" className="lg-input" type={show ? "text" : "password"} value={password}
                onChange={(e) => setPassword(e.target.value)} disabled={busy} autoComplete="current-password"
                placeholder="비밀번호를 입력하세요." aria-required="true" aria-invalid={error === "wrong"} />
              <button type="button" className="lg-eye" onClick={() => setShow((v) => !v)}
                aria-label={show ? "비밀번호 숨기기" : "비밀번호 보이기"} aria-pressed={show}>
                {show ? <EyeOff size={20} aria-hidden="true" /> : <Eye size={20} aria-hidden="true" />}
              </button>
            </div>
            {error === "wrong" && <Alert>아이디 또는 비밀번호가 맞지 않습니다</Alert>}
            {lockLeft > 0 && <Alert>로그인 시도가 많아 잠시 막혔습니다. {lockLeft}초 뒤 다시 시도해 주세요</Alert>}
            {error === "server" && <Alert>지금은 로그인할 수 없습니다. 잠시 후 다시 시도해 주세요</Alert>}
          </div>

          <button type="submit" className="lg-submit" disabled={blocked}>{busy ? "로그인 중…" : "로그인 →"}</button>
        </form>
      </main>

      <footer className="v4-foot"><span>WATT V1 · 내부 업무 서비스.</span></footer>
    </div>
  );
}

function Alert({ children }) {
  return (
    <span className="lg-alert" role="alert"><TriangleAlert size={14} aria-hidden="true" />{children}</span>
  );
}
