import { ChevronUp, CornerUpLeft, Search, SlidersHorizontal } from "lucide-react";
import { forwardRef, useCallback, useState } from "react";

import BottomSheet from "./BottomSheet.jsx";
import PeriodChip from "./PeriodChip.jsx";
import UnitSelect from "./UnitSelect.jsx";
import { DATA_MIN } from "../lib/facilities.js";
import { formatPeriod } from "../lib/labels.js";
import { useIsMobile } from "../lib/mobile.js";

// 이어서 질문하기(질문과 근거 맨 아래). 직전 답에서 이어받은 조건(설비·대상일)을 입력창 위에 보이고, 눌러 고치거나 지운다.
// 보낼 때는 지금 질문 API(한 질문씩)에 scope 로 함께 보낸다(문맥 해석 없음). "새 질문"은 이어받은 조건과 입력을 비운다.
// candidates: 직전 답의 수치 기간이 여럿이면 고를 수 있게 보이는 후보(어느 쪽이 "그날"인지 화면이 정하지 않는다)
const FollowUp = forwardRef(function FollowUp({ first = false, facilities, cond, onCond, candidates, publicUntil, dataUntil, text, onText, onSubmit, onNew }, inputRef) {
  const has = cond.units.length > 0 || cond.period !== null;
  const picked = (p) => cond.period && cond.period.start === p.start && cond.period.end === p.end;
  const mobile = useIsMobile();
  const [sheet, setSheet] = useState(false);
  const closeSheet = useCallback(() => setSheet(false), []);

  function submit(event) {
    event.preventDefault();
    if (!text.trim()) { inputRef.current?.focus(); return; }
    onSubmit();
  }

  const condBlock = (
    <>
      <div className="v4-cond qa-cond" role="group" aria-label="이어받을 조건">
        <UnitSelect list={facilities} selected={cond.units} onChange={(units) => onCond({ ...cond, units })} />
        <PeriodChip value={cond.period} min={DATA_MIN} max={publicUntil} label="대상 기간" dayLabel="대상일" onChange={(period) => onCond({ ...cond, period })} />
        {has && <button type="button" className="v4-link-muted" onClick={onNew}>새 질문</button>}
        <span className="v4-cond__hint">{has ? "지정한 조건이 질문보다 우선 적용됩니다" : "지정하지 않으면 질문 문장의 조건을 사용합니다"}</span>
      </div>
      {candidates.length > 1 && (
        <div className="qa-cands" role="group" aria-label="직전 답의 기간 후보">
          <span>직전 답의 기간</span>
          {candidates.slice(0, 4).map((p) => (
            <button key={`${p.start}${p.end}`} type="button" className={`v4-faq-chip${picked(p) ? " is-open" : ""}`} aria-pressed={picked(p)}
              onClick={() => onCond({ ...cond, period: picked(p) ? null : { start: p.start, end: p.end } })}>
              {formatPeriod(p.start, p.end)} <small>{p.names.join(" · ")}</small>
            </button>
          ))}
        </div>
      )}
    </>
  );
  // 휴대폰 화면: 조건 칩(설비 여러 개 · 기간)을 입력창 위 한 줄 요약으로 접고, 누르면 시트에서 고친다
  const summary = has
    ? [cond.units.length ? `설비 ${cond.units.length}기` : null, cond.period ? formatPeriod(cond.period.start, cond.period.end) : null].filter(Boolean).join(" · ")
    : "지정 안 함 · 질문 문장대로";

  return (
    <section className={`qa-panel qa-follow${mobile ? " m-follow" : ""}`} aria-label={first ? "질문하기" : "이어서 질문하기"}>
      <div className="qa-panel__head">
        <span className="qa-iconbox" aria-hidden="true"><CornerUpLeft size={22} /></span>
        <div><h3>{first ? "질문하기" : "이어서 질문하기"}</h3><p>{has ? "아래 조건을 이어받아 질문합니다. 조건을 눌러 고칠 수 있어요." : first ? "궁금한 내용을 질문해 보세요." : "새로운 질문을 이어서 해 보세요."}</p></div>
      </div>
      {mobile ? (
        <div className="m-follow__cond">
          <button type="button" className={`m-follow__sum${has ? " is-on" : ""}`} aria-haspopup="dialog" onClick={() => setSheet(true)}>
            <SlidersHorizontal size={13} aria-hidden="true" />
            <span><b>조건</b> {summary}</span>
            <ChevronUp size={13} aria-hidden="true" />
          </button>
          {has && <button type="button" className="v4-link-muted" onClick={onNew}>새 질문</button>}
        </div>
      ) : condBlock}
      <form className="v4-search qa-search" onSubmit={submit} role="search">
        <Search size={20} strokeWidth={2.5} className="v4-search__icon" aria-hidden="true" />
        <input ref={inputRef} className="v4-search__input" value={text} onChange={(e) => onText(e.target.value)} maxLength={4096}
          placeholder={first ? "궁금한 내용을 입력하세요" : "이어서 궁금한 내용을 입력하세요"} aria-label="질문 입력" />
        <button type="button" className="v4-search__clear" aria-label="지우기" onClick={() => { onText(""); inputRef.current?.focus(); }}>×</button>
        <button type="submit" className="v4-search__submit">질문하기 →</button>
      </form>
      {mobile && sheet && (
        <BottomSheet title="이어받을 조건" onClose={closeSheet}
          footer={<button type="button" className="m-sheet__done" onClick={closeSheet}>적용</button>}>
          <div className="m-follow__sheet">{condBlock}</div>
        </BottomSheet>
      )}
      <p className="qa-follow__note">질문 답 기준: 전체 제공 데이터 · ~{dataUntil} · "그날", "그중" 같은 말은 이어받지 않으니 조건 칩으로 지정해 주세요.</p>
    </section>
  );
});

export default FollowUp;
