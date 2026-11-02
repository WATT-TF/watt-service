import { Eye, EyeOff, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.js";
import logo from "../assets/watt-logo.png";
import { safeNext, useAuth } from "../lib/auth.js";

// LOGIN: 관리자가 만든 아이디로 로그인. 공용 상단바·하단바 없이 과제명 글자만 위쪽에 둔다.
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

  const lockLeft = Math.max(0, Math.ceil((lockedUntil - now) / 1000));
  useEffect(() => {
    if (!lockedUntil) return undefined;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [lockedUntil]);

  if (status === "in" && !busy) return <Navigate to={next} replace />;

  const canSubmit = loginId.trim() && password && !busy && lockLeft === 0;

  async function submit(event) {
    event.preventDefault();
    if (!canSubmit) return;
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
    <div className="login">
      <div className="login__brand">
        <img src={logo} alt="WATT" height="56" />
        <p className="login__name">보령 태양광 근거형 질의응답 PoC</p>
      </div>
      <form className="poc-card login__card" onSubmit={submit} noValidate>
        {expired && <p className="poc-note poc-body-sm" style={{ margin: 0 }}>로그인이 만료되었습니다. 다시 로그인해 주세요</p>}
        <div style={{ display: "grid", gap: "var(--poc-space-1)" }}>
          <h1 className="poc-heading" style={{ margin: 0 }}>로그인</h1>
          <p className="poc-caption poc-muted" style={{ margin: 0 }}>관리자가 만든 아이디로 로그인합니다</p>
        </div>

        <label className="poc-field">
          <span className="poc-label">아이디 <span className="poc-caption poc-muted">필수</span></span>
          <input className="poc-input" value={loginId} onChange={(e) => setLoginId(e.target.value)} disabled={busy}
            autoComplete="username" autoFocus placeholder="아이디 입력" />
        </label>

        <div className="poc-field">
          <label className="poc-label" htmlFor="login-password">비밀번호 <span className="poc-caption poc-muted">필수</span></label>
          <div style={{ position: "relative" }}>
            <input id="login-password" className="poc-input" type={show ? "text" : "password"} value={password}
              onChange={(e) => setPassword(e.target.value)} disabled={busy} autoComplete="current-password"
              style={{ paddingRight: 44 }} aria-invalid={error === "wrong"} />
            <button type="button" className="login__eye" onClick={() => setShow((v) => !v)}
              aria-label={show ? "비밀번호 숨기기" : "비밀번호 보이기"} aria-pressed={show}>
              {show ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
            </button>
          </div>
          {error === "wrong" && <Alert>아이디 또는 비밀번호가 맞지 않습니다</Alert>}
          {lockLeft > 0 && <Alert>로그인 시도가 많아 잠시 막혔습니다. {lockLeft}초 뒤 다시 시도해 주세요</Alert>}
          {error === "server" && <Alert>지금은 로그인할 수 없습니다. 잠시 후 다시 시도해 주세요</Alert>}
        </div>

        <button type="submit" className="poc-btn poc-btn--primary" disabled={!canSubmit}>{busy ? "로그인 중…" : "로그인"}</button>
      </form>
    </div>
  );
}

function Alert({ children }) {
  return (
    <span className="poc-error" role="alert" style={{ display: "flex", alignItems: "center", gap: "var(--poc-space-1)" }}>
      <TriangleAlert size={14} aria-hidden="true" />{children}
    </span>
  );
}
