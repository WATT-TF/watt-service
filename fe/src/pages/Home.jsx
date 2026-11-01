import { ArrowRight, FileText, Search, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useLocation, useNavigate, useOutletContext } from "react-router-dom";

import { IS_MOCK, fetchDashboardSummary } from "../api/queries.js";
import DataGlance from "../components/DataGlance.jsx";
import FacilityPicker from "../components/FacilityPicker.jsx";
import PeriodPicker from "../components/PeriodPicker.jsx";
import PresetBar from "../components/PresetBar.jsx";
import PresetEditor from "../components/PresetEditor.jsx";
import SmpDrawer from "../components/SmpDrawer.jsx";
import { useAuth } from "../lib/auth.js";
import { DATA_MIN } from "../lib/facilities.js";
import { useLoad, useScopeSync } from "../lib/hooks.js";
import { loadPresets, savePresets } from "../lib/presets.js";

// 홈(질문하기): 질문 입력 · 조회 조건(설비·기간) · 자주 하는 질문 · 자료 한눈에 보기(전일 SMP·기상).
// 기준 날짜는 실제 오늘이 아니라 자료 기준(공개 상한)이다. 리플레이면 시계를 따라 바뀐다.
// 보관함·검증로그에서 넘어오면 location.state 로 참고 문서({type,id,title}) 또는 질문 문장을 받는다.
export default function Home({ scope, onScope, onAsk }) {
  const basis = useOutletContext();
  const location = useLocation();
  const navigate = useNavigate();
  const { me } = useAuth();
  const user = me?.login_id;
  const publicUntil = basis.publicUntil;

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

  const question = text.trim();
  const scopeOk = scope.facilityIds.length > 0 && scope.start && scope.end && scope.end <= publicUntil;
  const canAsk = Boolean(question) && (reference || scopeOk);

  function submit(event) {
    event.preventDefault();
    if (!canAsk) return;
    onAsk(question, reference ? { references: [{ type: reference.type, id: reference.id }] } : undefined);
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
    <div className="h-home">
      <section className="h-hero">
        <h1>무엇을 확인할까요?</h1>
        <p>발전량·기상·SMP를 근거와 함께 확인하세요.</p>
        <form className="h-ask" onSubmit={submit}>
          <Search size={22} aria-hidden="true" className="h-ask__icon" />
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="궁금한 내용을 입력하세요" aria-label="질문 입력" maxLength={4096} />
          <button type="submit" className="h-btn h-btn--primary h-ask__btn" disabled={!canAsk}>질문하기 <ArrowRight size={20} aria-hidden="true" /></button>
        </form>
        {reference ? (
          <p className="h-ref">
            <FileText size={16} aria-hidden="true" /> 참고 문서 · <strong>{reference.title}</strong>
            <button type="button" className="h-link" onClick={() => setReference(null)}><X size={14} aria-hidden="true" /> 참고 해제</button>
            <span className="h-muted">참고 문서로 물을 때는 설비·기간 조건을 함께 보내지 않아요(API 규칙).</span>
          </p>
        ) : <p className="h-hint">예: 이 기간 발전량은? · 설비별 이용률 비교 · 추정 정산액은?</p>}
      </section>

      <div className={`h-filters${reference ? " is-off" : ""}`} aria-disabled={Boolean(reference)}>
        <div className="h-filters__group">
          <span className="h-label">조회 조건</span>
          <FacilityPicker list={facilities} selected={scope.facilityIds} onApply={(ids) => onScope({ ...scope, facilityIds: ids })} />
          <PeriodPicker key={publicUntil} value={{ start: scope.start, end: scope.end }} min={DATA_MIN} max={publicUntil}
            onApply={(p) => onScope({ ...scope, ...p })} />
        </div>
        <span className="h-divider" aria-hidden="true" />
        <PresetBar presets={presets.items} scope={scope} allIds={allIds} onPick={setText} onEdit={() => setEditing(true)} />
      </div>
      {(presets.recovered || saveFailed) && (
        <p className="h-notice" role="status">
          {presets.recovered ? "저장된 자주 하는 질문의 형식이 맞지 않아 기본값으로 되돌렸어요." : "이 브라우저에 저장하지 못해 이번 화면에서만 적용돼요."}
        </p>
      )}

      <DataGlance date={publicUntil} summary={summary} mock={IS_MOCK} onRetry={summary.reload} onOpenSmp={() => setSmpOpen(true)} />

      {editing && <PresetEditor initial={presets.items} onSave={save} onClose={closeEditor} />}
      {smpOpen && smp?.status === "ok" && <SmpDrawer smp={smp} onClose={closeSmp} />}
    </div>
  );
}
