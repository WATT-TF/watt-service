import { FileText, Search, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useOutletContext } from "react-router-dom";

import { IS_MOCK, fetchDashboardSummary } from "../api/queries.js";
import logo from "../assets/watt-logo.png";
import DataGlance from "../components/DataGlance.jsx";
import PeriodPicker from "../components/PeriodPicker.jsx";
import PresetBar from "../components/PresetBar.jsx";
import PresetEditor from "../components/PresetEditor.jsx";
import SmpDrawer from "../components/SmpDrawer.jsx";
import UnitSelect from "../components/UnitSelect.jsx";
import { useAuth } from "../lib/auth.js";
import { lastCompleteMonth, minDay, periodDashLabel } from "../lib/dataDates.js";
import { DATA_MIN, EMPTY_CONDITION } from "../lib/facilities.js";
import { useLoad, useScopeSync } from "../lib/hooks.js";
import { loadPresets, savePresets } from "../lib/presets.js";

// 메인(MAIN v4): 로고·문구 · 조회 조건(설비·기간, 기본 미지정) · 질문 검색창 · 자주 하는 질문 · 자료 한눈에 보기(전일 SMP·날씨).
// 조건을 지정하지 않으면 scope 없이 질문 문장만 보낸다. 지정한 칸만 scope 로 보낸다(be 가 [조건] 줄로 질문 앞에 붙임).
// 기준 날짜는 실제 오늘이 아니라 자료 기준(공개 상한)이다. 리플레이면 시계를 따라 바뀐다.
// 보관함·검증로그에서 넘어오면 location.state 로 참고 문서({type,id,title}) 또는 질문 문장을 받는다.
export default function Home({ condition, onCondition, scope, onScope, onAsk }) {
  const basis = useOutletContext();
  const location = useLocation();
  const navigate = useNavigate();
  const { me } = useAuth();
  const user = me?.login_id;
  const publicUntil = basis.publicUntil;
  const input = useRef(null);

  const [text, setText] = useState(() => location.state?.question ?? "");
  const [reference, setReference] = useState(() => location.state?.reference ?? null);
  const [presets, setPresets] = useState(() => loadPresets(user));
  const [saveFailed, setSaveFailed] = useState(false);
  const [editing, setEditing] = useState(false);
  const [smpOpen, setSmpOpen] = useState(false);

  useEffect(() => { setPresets(loadPresets(user)); }, [user]);
  // 넘겨받은 값은 한 번만 쓴다(새로고침하면 남지 않게)
  useEffect(() => { if (location.state) navigate(".", { replace: true, state: null }); }, [location.state, navigate]);

  const { facilities, allIds } = useScopeSync(basis, scope, onScope);
  const summary = useLoad(() => fetchDashboardSummary(publicUntil), basis.loaded ? publicUntil : null);

  // 자료 기준이 바뀌면(리플레이 시계) 목록에 없는 설비와 공개 상한 뒤 기간은 조건에서 뺀다
  useEffect(() => {
    if (!facilities.data) return;
    const units = condition.units.filter((id) => allIds.includes(id));
    if (units.length !== condition.units.length) onCondition({ ...condition, units });
  }, [facilities.data, allIds, condition, onCondition]);
  useEffect(() => {
    if (basis.loaded && condition.period && condition.period.end > publicUntil) onCondition({ ...condition, period: null });
  }, [basis.loaded, publicUntil, condition, onCondition]);

  const { units, period } = condition;
  const hasCondition = units.length > 0 || period !== null;
  const question = text.trim();
  // 자주 하는 질문 [설비]·[기간] 자리: 지정 안 함이면 전체 설비·최근 완료월
  const fillScope = { facilityIds: units.length ? units : allIds, ...(period ?? lastCompleteMonth(publicUntil, DATA_MIN)) };

  function submit(event) {
    event.preventDefault();
    if (!question) { input.current?.focus(); return; } // 시안처럼 버튼은 늘 파랑, 빈 질문은 보내지 않고 입력창으로
    if (reference) onAsk(question, { references: [{ type: reference.type, id: reference.id }] });
    else onAsk(question, { scope: hasCondition ? { facilityIds: units, start: period?.start ?? null, end: period?.end ?? null } : null });
  }

  function clearText() {
    setText("");
    input.current?.focus();
  }

  // 기상 자료 없음 카드: 마지막 제공일이 든 달을 기간 조건으로 지정하고 질문을 받는다
  function askWeatherPeriod(lastAvailable) {
    setReference(null);
    onCondition({ ...condition, period: lastCompleteMonth(minDay(lastAvailable, publicUntil), DATA_MIN) });
    input.current?.focus();
  }

  const save = useCallback((items) => {
    setSaveFailed(!savePresets(user, items));
    setPresets({ items, recovered: false, stored: true });
    setEditing(false);
  }, [user]);
  const closeEditor = useCallback(() => setEditing(false), []);
  const closeSmp = useCallback(() => setSmpOpen(false), []);
  const smp = summary.data?.smp;

  return (
    <div className="v4-main">
      <section className="v4-hero">
        <img className="v4-hero__logo" src={logo} alt="WATT" />
        <span className="v4-hero__div" aria-hidden="true" />
        <div className="v4-hero__copy">
          <span className="v4-pill-mono">SOLAR DATA Q&amp;A · PoC</span>
          <p className="v4-hero__l1">햇빛이 만든 깨끗한 전력, 그 하루를<br /><b>데이터로 정확하게 기록합니다.</b></p>
          <p className="v4-hero__l2">근거 있는 숫자로 더 밝은 에너지의 내일을 함께 만듭니다.</p>
        </div>
      </section>

      <section className={`v4-cond${reference ? " is-off" : ""}`} aria-label="조회 조건" aria-disabled={Boolean(reference)}>
        <UnitSelect list={facilities} selected={units} onChange={(next) => onCondition({ ...condition, units: next })} />
        <PeriodPicker key={publicUntil} value={period} min={DATA_MIN} max={publicUntil}
          onApply={(p) => onCondition({ ...condition, period: p })}
          trigger={({ open, toggle }) => (
            <div className={`v4-cond-chip${period ? " is-active" : ""}`}>
              <button type="button" className="v4-cond-chip__value" aria-haspopup="dialog" aria-expanded={open} onClick={toggle}>
                <span className="v4-cond-chip__label">기간</span>
                {period ? periodDashLabel(period) : "지정 안 함"}
                <span className="v4-caret" aria-hidden="true">{open ? "▲" : "▼"}</span>
              </button>
              {period && <button type="button" className="v4-cond-chip__clear" aria-label="기간 해제" onClick={() => onCondition({ ...condition, period: null })}>×</button>}
            </div>
          )} />
        {hasCondition && <button type="button" className="v4-link-muted" onClick={() => onCondition(EMPTY_CONDITION)}>초기화</button>}
        <span className="v4-cond__hint">{hasCondition ? "지정한 조건이 질문보다 우선 적용됩니다" : "지정하지 않으면 질문 문장의 조건을 사용합니다"}</span>
      </section>

      <form className="v4-search" onSubmit={submit} role="search">
        <Search size={20} strokeWidth={2.5} className="v4-search__icon" aria-hidden="true" />
        <input ref={input} className="v4-search__input" value={text} onChange={(e) => setText(e.target.value)} maxLength={4096}
          placeholder="예: 지난달 발전량은? · 설비별 이용률 비교 · 추정 정산액은?" aria-label="질문 입력" />
        <button type="button" className="v4-search__clear" aria-label="지우기" onClick={clearText}>×</button>
        <button type="submit" className="v4-search__submit">질문하기 →</button>
      </form>
      {reference && (
        <p className="v4-ref">
          <FileText size={16} aria-hidden="true" /> 참고 문서 · <strong>{reference.title}</strong>
          <button type="button" className="v4-link-primary" onClick={() => setReference(null)}><X size={12} aria-hidden="true" /> 참고 해제</button>
          <span className="v4-ink-3">참고 문서로 물을 때는 설비·기간 조건을 함께 보내지 않아요(API 규칙).</span>
        </p>
      )}

      <PresetBar presets={presets.items} scope={fillScope} allIds={allIds} onPick={setText}
        onEdit={() => setEditing(true)} onDetail={() => navigate("/questions")} />
      {(presets.recovered || saveFailed) && (
        <p className="v4-notice" role="status">
          {presets.recovered ? "저장된 자주 하는 질문의 형식이 맞지 않아 기본값으로 되돌렸어요." : "이 브라우저에 저장하지 못해 이번 화면에서만 적용돼요."}
        </p>
      )}

      <DataGlance date={publicUntil} asOfDate={summary.data?.data_basis?.as_of_date ?? basis.asOfDate} summary={summary} mock={IS_MOCK}
        onRetry={summary.reload} onOpenSmp={() => setSmpOpen(true)} onAskWeather={askWeatherPeriod} />

      {editing && <PresetEditor initial={presets.items} onSave={save} onClose={closeEditor} />}
      {smpOpen && smp?.status === "ok" && <SmpDrawer smp={smp} onClose={closeSmp} />}
    </div>
  );
}
