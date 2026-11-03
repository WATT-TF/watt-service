import { useCallback, useEffect, useMemo, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { setUnauthorizedHandler } from "../api/client.js";
import { fetchMe, login as apiLogin, logout as apiLogout, register as apiRegister } from "../api/queries.js";
import { AuthContext, useAuth } from "../lib/auth.js";

export default function AuthProvider({ children }) {
  const [state, setState] = useState({ status: "checking", expired: false });

  useEffect(() => {
    setUnauthorizedHandler(() => setState((s) => (s.status === "in" ? { status: "out", expired: true } : s)));
    // /api/me 가 401 이 아닌 오류(서버 꺼짐 등)면 로그인 화면으로 보내고, 거기서 다시 시도하게 한다.
    fetchMe()
      .then((me) => setState({ status: me ? "in" : "out", expired: false, me: me ?? null }))
      .catch(() => setState({ status: "out", expired: false }));
    return () => setUnauthorizedHandler(() => {});
  }, []);

  const login = useCallback(async (loginId, password) => {
    const me = await apiLogin(loginId, password);
    setState({ status: "in", expired: false, me: me ?? { login_id: loginId } }); // me.login_id: 홈 자주 하는 질문 저장 키
  }, []);

  // 공개 가입은 성공하면 바로 로그인된 상태다(be 가 세션 쿠키를 준다)
  const register = useCallback(async (fields) => {
    const me = await apiRegister(fields);
    setState({ status: "in", expired: false, me: me ?? { login_id: fields.loginId } });
  }, []);

  // 로그아웃 요청이 실패해도 화면은 LOGIN 으로 보낸다(확인 팝업 없음).
  const logout = useCallback(async () => {
    try {
      await apiLogout();
    } finally {
      setState({ status: "out", expired: false, loggedOut: true });
    }
  }, []);

  const value = useMemo(() => ({ ...state, login, register, logout }), [state, login, register, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// 로그인이 필요한 화면. 로그인 전·만료면 /login?next=<지금 경로> 로 보낸다(로그아웃은 next 없이).
// 처음 들어와 첫 화면(/)을 열면 랜딩을 먼저 보여 준다. 로그아웃·세션 만료 뒤에는 로그인 화면으로 바로 간다.
export function RequireAuth({ children }) {
  const { status, loggedOut, expired } = useAuth();
  const location = useLocation();
  if (status === "checking") return null;
  if (status === "out") {
    const next = `${location.pathname}${location.search}`;
    if (next === "/" && !loggedOut && !expired) return <Navigate to="/landing" replace />;
    return <Navigate to={loggedOut || next === "/" ? "/login" : `/login?next=${encodeURIComponent(next)}`} replace />;
  }
  return children;
}
