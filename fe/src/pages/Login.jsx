import { Eye, EyeOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.js";
import AuthShell, { Alert } from "../components/AuthShell.jsx";
import { safeNext, useAuth } from "../lib/auth.js";

// LOGIN(11/02 시안): 공용 틀(AuthShell) 오른쪽에 로그인 폼. 계정은 회원가입(/signup)이나 관리자(make user-add)가 만든다.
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
    <AuthShell>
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
          <p className="lg-switch">계정이 없나요? <Link to={next === "/" ? "/signup" : `/signup?next=${encodeURIComponent(next)}`}>회원가입</Link></p>
        </form>
    </AuthShell>
  );
}
