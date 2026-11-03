import { useCallback, useEffect, useMemo, useState } from "react";

import { ApiError, setReachableHandler } from "../api/client.js";
import { STATUS_POLL_MS, fetchFacilities, fetchStatus } from "../api/queries.js";
import { lastCompleteMonth } from "./dataDates.js";
import { ALL_FACILITY_IDS, DATA_MIN } from "./facilities.js";

// 상단바 색 점·하단바 자료 기준(COM_01·COM_02). 1분마다 ST1 을 부르고,
// 어느 API 든 응답 없음·5xx 면 빨강(마지막 응답 기준).
// 결과 { status: normal|replay|offline, mode, publicUntil, asOfDate, latestDataDates, replayGeneration, loaded, replay, refresh }
// refresh(): 1분을 기다리지 않고 바로 다시 읽는다(리플레이 세대가 바뀌었다는 오류를 받았을 때).
export function useDataStatus() {
  const [basis, setBasis] = useState({ mode: "normal", publicUntil: "2026-08-31", asOfDate: null, latestDataDates: null, replayGeneration: null, loaded: false });
  const [offline, setOffline] = useState(false);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    setReachableHandler((ok) => setOffline(!ok));
    let alive = true;
    const poll = () => fetchStatus()
      .then((s) => { if (alive) { setBasis({ ...s, loaded: true }); setOffline(false); } })
      .catch((e) => { if (alive && !(e instanceof ApiError && e.status === 401)) setOffline(true); });
    poll();
    const t = setInterval(poll, STATUS_POLL_MS);
    return () => { alive = false; clearInterval(t); setReachableHandler(() => {}); };
  }, [nonce]);

  const refresh = useCallback(() => setNonce((n) => n + 1), []);
  return { ...basis, status: offline ? "offline" : basis.mode, replay: basis.mode === "replay", refresh };
}

// 팝오버·모달 닫기: 바깥 누르기와 Esc. open 일 때만 듣는다.
export function useDismiss(ref, open, onClose) {
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) onClose(); };
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [ref, open, onClose]);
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

// 조회 조건(설비·기간)을 자료 기준에 맞춘다. 홈·질문과 근거 화면이 같이 쓴다.
// - 설비 목록은 /api/facilities(리플레이면 시계 기준으로 잘림). 처음 값(FE 8기)이면 받은 목록 전체로 맞춘다.
// - 기간이 공개 상한 밖이면 최근 완료월로 맞춘다.
export function useScopeSync(basis, scope, onScope) {
  const ready = basis.loaded ? basis.publicUntil : null;
  const facilities = useLoad(() => fetchFacilities(basis.publicUntil), ready);
  const allIds = useMemo(() => (facilities.data ?? []).map((f) => f.id), [facilities.data]);

  useEffect(() => {
    if (!facilities.data) return;
    const wasDefault = ALL_FACILITY_IDS.every((id) => scope.facilityIds.includes(id));
    const kept = scope.facilityIds.filter((id) => allIds.includes(id));
    const next = wasDefault || kept.length === 0 ? allIds : kept;
    if (next.join() !== scope.facilityIds.join()) onScope({ ...scope, facilityIds: next });
  }, [facilities.data, allIds, scope, onScope]);

  useEffect(() => {
    if (!basis.loaded) return;
    const bad = !scope.start || !scope.end || scope.start > scope.end || scope.start < DATA_MIN || scope.end > basis.publicUntil;
    if (bad) onScope({ ...scope, ...lastCompleteMonth(basis.publicUntil, DATA_MIN) });
  }, [basis.loaded, basis.publicUntil, scope, onScope]);

  return { facilities, allIds: allIds.length ? allIds : ALL_FACILITY_IDS };
}
