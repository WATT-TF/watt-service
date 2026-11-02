import { Eye, EyeOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.js";
import AuthShell, { Alert } from "../components/AuthShell.jsx";
import { safeNext, useAuth } from "../lib/auth.js";

// 회원가입(P3-B05, 공개 가입): 가입하면 바로 로그인된다. 소속은 자유 입력(비우면 없음).
// 형식은 be 와 같은 규칙으로 먼저 보고(아이디 = make user-add 규칙, 비밀번호 8자 이상), 최종 판단은 be 응답을 따른다.
const LOGIN_ID = /^[a-z0-9][a-z0-9._-]{1,31}$/;
const MIN_PASSWORD = 8;
const MAX_TEXT = 40;

export default function Signup() {
  const { status, register } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const next = safeNext(params.get("next"));

  const [form, setForm] = useState({ loginId: "", name: "", team: "", password: "", confirm: "" });
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null); // { field?, text }
  const [lockedUntil, setLockedUntil] = useState(0);
  const [now, setNow] = useState(Date.now());
  const refs = { loginId: useRef(null), name: useRef(null), team: useRef(null), password: useRef(null), confirm: useRef(null) };

  const lockLeft = Math.max(0, Math.ceil((lockedUntil - now) / 1000));
  useEffect(() => {
    if (!lockedUntil) return undefined;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [lockedUntil]);

  if (status === "in" && !busy) return <Navigate to={next} replace />;

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));
  const blocked = busy || lockLeft > 0;

  // 화면에서 먼저 보는 형식 오류. 첫 번째 것만 돌려준다
  function check() {
    const loginId = form.loginId.trim();
    if (!LOGIN_ID.test(loginId)) return { field: "loginId", text: "아이디는 영문 소문자·숫자·._- 2~32자이고, 첫 글자는 소문자나 숫자입니다" };
    if (!form.name.trim()) return { field: "name", text: "이름을 입력하세요" };
    if (form.name.trim().length > MAX_TEXT) return { field: "name", text: `이름은 ${MAX_TEXT}자까지입니다` };
    if (form.team.trim().length > MAX_TEXT) return { field: "team", text: `소속은 ${MAX_TEXT}자까지입니다` };
    if (form.password.length < MIN_PASSWORD) return { field: "password", text: `비밀번호는 ${MIN_PASSWORD}자 이상입니다` };
    if (form.password !== form.confirm) return { field: "confirm", text: "비밀번호가 서로 다릅니다" };
    return null;
  }

  async function submit(event) {
    event.preventDefault();
    if (blocked) return;
    const problem = check();
    if (problem) {
      setError(problem);
      refs[problem.field].current?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await register({ loginId: form.loginId.trim(), name: form.name.trim(), team: form.team.trim(), password: form.password });
      navigate(next, { replace: true });
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && e.status === 409) {
        setError({ field: "loginId", text: "이미 쓰는 아이디입니다. 다른 아이디를 입력하세요" });
        refs.loginId.current?.focus();
      } else if (e instanceof ApiError && e.status === 422) {
        setError({ text: `입력을 확인해 주세요 (${e.message})` });
      } else if (e instanceof ApiError && e.status === 429) {
        setLockedUntil(Date.now() + (Number(e.detail?.retry_after_s) || 60) * 1000);
        setNow(Date.now());
      } else if (e instanceof ApiError && e.status === 404) {
        setError({ text: "이 환경에서는 회원가입을 쓸 수 없습니다. 관리자에게 계정을 요청하세요" });
      } else {
        setError({ text: "지금은 가입할 수 없습니다. 잠시 후 다시 시도해 주세요" });
      }
    }
  }

  const invalid = (field) => error?.field === field;
  const fieldError = (field) => invalid(field) && <Alert>{error.text}</Alert>;

  return (
    <AuthShell>
      <form className="lg-form lg-form--signup" onSubmit={submit} noValidate>
        <div className="lg-form__head">
          <h1>회원가입</h1>
          <p>가입하면 바로 로그인됩니다.</p>
        </div>

        <label className="lg-field">
          <span>아이디</span>
          <input ref={refs.loginId} className="lg-input" value={form.loginId} onChange={set("loginId")} disabled={busy}
            autoComplete="username" autoFocus placeholder="예: kim.sj" aria-required="true" aria-invalid={invalid("loginId")} />
          <span className="lg-hint">영문 소문자·숫자·._- 2~32자</span>
          {fieldError("loginId")}
        </label>

        <label className="lg-field">
          <span>이름</span>
          <input ref={refs.name} className="lg-input" value={form.name} onChange={set("name")} disabled={busy}
            autoComplete="name" placeholder="이름을 입력하세요." aria-required="true" aria-invalid={invalid("name")} />
          {fieldError("name")}
        </label>

        <label className="lg-field">
          <span>소속<span className="lg-optional">선택</span></span>
          <input ref={refs.team} className="lg-input" value={form.team} onChange={set("team")} disabled={busy}
            autoComplete="organization" placeholder="예: 신재생운영팀" aria-invalid={invalid("team")} />
          <span className="lg-hint">보관함의 "우리 팀" 문서는 소속 글자가 같은 사람끼리 묶입니다</span>
          {fieldError("team")}
        </label>

        <div className="lg-field">
          <label htmlFor="signup-password">비밀번호</label>
          <div className="lg-pw">
            <input ref={refs.password} id="signup-password" className="lg-input" type={show ? "text" : "password"} value={form.password}
              onChange={set("password")} disabled={busy} autoComplete="new-password" placeholder={`${MIN_PASSWORD}자 이상`}
              aria-required="true" aria-invalid={invalid("password")} />
            <button type="button" className="lg-eye" onClick={() => setShow((v) => !v)}
              aria-label={show ? "비밀번호 숨기기" : "비밀번호 보이기"} aria-pressed={show}>
              {show ? <EyeOff size={20} aria-hidden="true" /> : <Eye size={20} aria-hidden="true" />}
            </button>
          </div>
          {fieldError("password")}
        </div>

        <label className="lg-field">
          <span>비밀번호 확인</span>
          <input ref={refs.confirm} className="lg-input" type={show ? "text" : "password"} value={form.confirm} onChange={set("confirm")}
            disabled={busy} autoComplete="new-password" placeholder="한 번 더 입력하세요." aria-required="true" aria-invalid={invalid("confirm")} />
          {fieldError("confirm")}
        </label>

        {error && !error.field && <Alert>{error.text}</Alert>}
        {lockLeft > 0 && <Alert>가입 시도가 많아 잠시 막혔습니다. {lockLeft}초 뒤 다시 시도해 주세요</Alert>}

        <button type="submit" className="lg-submit" disabled={blocked}>{busy ? "가입 중…" : "가입하고 시작하기 →"}</button>
        <p className="lg-switch">이미 계정이 있나요? <Link to={next === "/" ? "/login" : `/login?next=${encodeURIComponent(next)}`}>로그인</Link></p>
      </form>
    </AuthShell>
  );
}
