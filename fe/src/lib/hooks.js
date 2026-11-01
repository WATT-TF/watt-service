import { useCallback, useEffect, useState } from "react";

import { ApiError, setReachableHandler } from "../api/client.js";
import { STATUS_POLL_MS, fetchStatus } from "../api/queries.js";

// 상단바 색 점·하단바 자료 기준(COM_01·COM_02). 1분마다 ST1 을 부르고,
// 어느 API 든 응답 없음·5xx 면 빨강(마지막 응답 기준). 결과 { status: normal|replay|offline, publicUntil }
export function useDataStatus() {
  const [basis, setBasis] = useState({ mode: "normal", publicUntil: "2026-08-31" });
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    setReachableHandler((ok) => setOffline(!ok));
    let alive = true;
    const poll = () => fetchStatus()
      .then((s) => { if (alive) { setBasis(s); setOffline(false); } })
      .catch((e) => { if (alive && !(e instanceof ApiError && e.status === 401)) setOffline(true); });
    poll();
    const t = setInterval(poll, STATUS_POLL_MS);
    return () => { alive = false; clearInterval(t); setReachableHandler(() => {}); };
  }, []);

  return { status: offline ? "offline" : basis.mode, publicUntil: basis.publicUntil, replay: basis.mode === "replay" };
}

// 시작 시각부터 지난 초. 1초마다 바뀐다(만드는 중 카드·보고서 만드는 중 안내).
export function useElapsed(startedAt) {
  const [sec, setSec] = useState(0);
  useEffect(() => {
    if (!startedAt) return undefined;
    const tick = () => setSec(Math.floor((Date.now() - startedAt) / 1000));
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, [startedAt]);
  return sec;
}

// API 한 번 불러오기. key 가 바뀌면 다시 부른다. 결과: { status: loading|done|error, data, error, reload }
export function useLoad(load, key) {
  const [state, setState] = useState({ status: "loading", data: null, error: null });
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    if (key == null) return undefined;
    let alive = true;
    setState((s) => ({ ...s, status: "loading" }));
    load()
      .then((data) => alive && setState({ status: "done", data, error: null }))
      .catch((error) => alive && setState({ status: "error", data: null, error }));
    return () => { alive = false; };
    // load 는 key 로만 바뀐다고 본다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, nonce]);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, reload };
}
