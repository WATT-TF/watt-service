import { Bookmark, ChevronDown, Code2, Ellipsis, FileSearch, MessageSquareText, MessagesSquare } from "lucide-react";
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import { AnswerText, EvidencePanel, ResultPanel } from "./AnswerParts.jsx";
import BottomSheet from "./BottomSheet.jsx";
import ChartView from "./ChartView.jsx";
import SolarMotion from "./SolarMotion.jsx";
import { AnswerChip } from "./WChips.jsx";
import { useElapsed } from "../lib/hooks.js";
import { figureFacilities, figurePeriods, resultView } from "../lib/answerParts.js";
import { CAVEAT_LABEL, ERROR_TEXT, STATUS_LABEL, formatFigure, formatPeriod, isVerified, metaText } from "../lib/labels.js";
import { useIsMobile } from "../lib/mobile.js";

// 휴대폰 화면: 근거와 한계 · 결과 상세를 접어 둔다(데이터 한계는 답 카드에 늘 보인다). 기본은 접힘
function Fold({ title, sub, children }) {
  return (
    <details className="m-fold">
      <summary><span>{title}</span>{sub && <small>{sub}</small>}<ChevronDown size={18} aria-hidden="true" /></summary>
      {children}
    </details>
  );
}

// 답 기다리는 동안: 메인 아래와 같은 햇살·패널 그림(움직임) + 경과 초
function Pending({ startedAt }) {
  const sec = useElapsed(startedAt);
  return (
    <div className="qa-answer__waitrow">
      <SolarMotion inline />
      <p className="qa-answer__wait"><strong>{sec}초 경과</strong> · 최대 120초</p>
    </div>
  );
}

// 답변 범위 칩(be answer_scope: 응답 수치의 설비·기간, 질문 때 고른 설비가 있으면 그 설비)
function ScopeChips({ scope }) {
  if (!scope) return null;
  const ids = scope.facility_ids ?? [];
  return (
    <span className="qa-chips">
      {scope.period && <span className="qa-chip">기간 {formatPeriod(scope.period.start, scope.period.end)}</span>}
      {ids.length > 0 && <span className="qa-chip" title={ids.join(", ")}>설비 {ids.length <= 2 ? ids.join(", ") : `${ids[0]} 외 ${ids.length - 1}기`}</span>}
    </span>
  );
}

// 휴대폰 답 카드: 수치 칸(응답 figures 값 그대로, 최대 4칸) + 집계 기간 · 설비 · 데이터 한계 상자(늘 보임)
function MobileFigures({ answer }) {
  const { headlines, bars } = resultView(answer.figures ?? []);
  const tiles = [...headlines, ...bars].slice(0, 4);
  if (!tiles.length) return null;
  return (
    <div className="m-tiles">
      {tiles.map((f, i) => (
        <div key={i} className="m-tile">
          <span>{f.name}</span>
          <strong>{formatFigure(f.value)}</strong>
          <small>{f.unit}</small>
        </div>
      ))}
    </div>
  );
}

function MobileScope({ answer }) {
  const periods = figurePeriods(answer.figures ?? []);
  const ids = figureFacilities(answer.figures ?? []);
  const caveats = answer.data_caveats ?? [];
  return (
    <dl className="m-scope">
      {periods.length > 0 && <div><dt>집계 기간</dt><dd>{periods.map((p) => formatPeriod(p.start, p.end)).join(", ")}</dd></div>}
      {ids.length > 0 && <div><dt>설비</dt><dd>{ids.length <= 3 ? ids.join(", ") : `${ids.slice(0, 3).join(", ")} 외 ${ids.length - 3}기`} <small>{ids.length}기</small></dd></div>}
      {caveats.length > 0 && <div className="is-warn"><dt>데이터 한계</dt><dd>{caveats.map((c) => <span key={c}>{CAVEAT_LABEL[c]?.text ?? CAVEAT_LABEL[c]?.label ?? c}</span>)}</dd></div>}
    </dl>
  );
}

// 접힌 이전 질문 한 줄. 누르면 다시 펼친다
function Folded({ card, onExpand }) {
  const label = card.status === "done" && card.answer ? STATUS_LABEL[card.answer.status]?.label : card.status === "pending" ? "만드는 중" : card.status === "failed" ? "시스템 오류" : "검증 차단";
  return (
    <button type="button" className="qa-folded" onClick={onExpand} aria-expanded="false">
      <MessagesSquare size={16} aria-hidden="true" />
      <span className="qa-folded__q">{card.question}</span>
      <span className="qa-folded__state">{label}</span>
      <ChevronDown size={16} aria-hidden="true" />
    </button>
  );
}

// 질문 1건: 질문·답변 카드 → (검증을 통과한 답만) 근거와 한계 · 결과 상세 → 그래프.
// 검증을 통과하지 못한 답은 그리지 않고 차단 카드로 보인다(07 원칙 ③). 시각은 서버 기록이 응답에 없어 표시하지 않는다.
export default function QuestionCard({ card, collapsed, onExpand, onScrap, onReask, onAlternative }) {
  const [json, setJson] = useState(false);
  const [more, setMore] = useState(false);
  const mobile = useIsMobile();
  const closeMore = useCallback(() => setMore(false), []);
  if (collapsed) return <Folded card={card} onExpand={onExpand} />;
  const a = card.status === "done" && isVerified(card.answer) ? card.answer : null;
  const caveats = a?.data_caveats ?? [];
  const took = card.elapsedMs != null ? `응답 ${(card.elapsedMs / 1000).toFixed(1)}초` : null;
  // 휴대폰 화면은 버튼 4개를 "더 보기" 시트 하나로 모은다. 누르면 시트를 닫고 같은 일을 한다
  const act = (fn) => () => { setMore(false); fn(); };
  const actions = (
    <>
      <button type="button" className="h-btn h-btn--plain" onClick={act(() => onReask(card))}><MessageSquareText size={16} aria-hidden="true" /> 다시 묻기</button>
      {a && (
        <button type="button" className="h-btn h-btn--plain" onClick={act(() => onScrap(card))} disabled={(card.scrap ?? "idle") !== "idle"}>
          <Bookmark size={16} aria-hidden="true" /> {card.scrap === "saving" ? "저장 중…" : card.scrap === "saved" ? "스크랩됨" : "스크랩"}
        </button>
      )}
      {card.queryId && <Link className="h-btn h-btn--plain" to={`/logs/${encodeURIComponent(card.queryId)}`}><FileSearch size={16} aria-hidden="true" /> 검증 상세</Link>}
      {a && <button type="button" className="h-btn h-btn--plain" aria-expanded={json} onClick={act(() => setJson(!json))}><Code2 size={16} aria-hidden="true" /> JSON {json ? "닫기" : "보기"}</button>}
    </>
  );
  const panels = a && (mobile ? (
    <>
      <Fold title="근거와 한계" sub={caveats.length ? `데이터 한계 ${caveats.length}` : null}><EvidencePanel answer={a} /></Fold>
      <Fold title="결과 상세" sub={`수치 ${(a.figures ?? []).length}개`}><ResultPanel answer={a} /></Fold>
    </>
  ) : (
    <div className="qa-grid">
      <EvidencePanel answer={a} />
      <ResultPanel answer={a} />
    </div>
  ));

  const meta = a ? metaText(a.meta) || took : [took, card.status === "blocked" ? `재시도 ${card.retryCount ?? 2}회` : null].filter(Boolean).join(" · ");
  if (mobile) {
    return (
      <article className="qa-thread" aria-label={card.question}>
        <p className="m-qbubble">{card.question}</p>
        <section className="qa-card m-acard">
          <div className="qa-row">
            {a && <AnswerChip status={a.status} />}
            {card.status === "blocked" && <span className="w-chip w-chip--blocked">검증 차단</span>}
            {card.status === "failed" && <span className="w-chip w-chip--failed">시스템 오류</span>}
            {card.status !== "pending" && meta && <span className="h-muted">{meta}</span>}
          </div>
          {card.status === "pending" && <Pending startedAt={card.startedAt} />}
          {card.status === "failed" && <p className="qa-answer__note">시스템 문제로 답을 만들지 못했어요. 잠시 뒤 다시 질문해 주세요. ({ERROR_TEXT[card.errorCode] ?? ERROR_TEXT.other_error})</p>}
          {(card.status === "blocked" || (card.status === "done" && !a)) && (
            <p className="qa-answer__note">근거로 확인되지 않은 수치는 내보내지 않아요.{card.reason ? ` 막힌 이유 · ${card.reason}` : ""}</p>
          )}
          {a && (
            <>
              <AnswerText text={a.answer_summary} figures={a.figures ?? []} />
              <MobileFigures answer={a} />
              <MobileScope answer={a} />
              {a.interpretation && <p className="qa-answer__note"><i className="w-tag">추정</i> {a.interpretation}</p>}
              {a.status === "refused" && onAlternative && (card.alternatives ?? []).map((alt) => (
                <p key={alt} className="w-info">대안 · {alt} <button type="button" className="h-link" onClick={() => onAlternative(alt)}>대안으로 질문하기</button></p>
              ))}
            </>
          )}
          {card.status !== "pending" && (
            <div className="qa-actions">
              <button type="button" className="h-btn h-btn--plain m-more" aria-haspopup="dialog" onClick={() => setMore(true)}><Ellipsis size={18} aria-hidden="true" /> 더 보기</button>
            </div>
          )}
          {more && <BottomSheet title="이 답으로" onClose={closeMore}><div className="m-actions">{actions}</div></BottomSheet>}
          {json && a && <pre className="w-json">{JSON.stringify(a, null, 2)}</pre>}
        </section>
        {panels}
        {a?.chart && <section className="qa-panel"><ChartView chart={a.chart} /></section>}
      </article>
    );
  }

  return (
    <article className="qa-thread" aria-label={card.question}>
      <section className="qa-card">
        <div className="qa-row">
          <span className="qa-avatar qa-avatar--q" aria-hidden="true"><MessagesSquare size={16} /></span>
          <span className="qa-row__label">질문</span>
          <ScopeChips scope={a ? card.answerScope : null} />
        </div>
        <p className="qa-question">{card.question}</p>
        <hr className="qa-divider" />
        <div className="qa-row">
          <span className="qa-avatar qa-avatar--a" aria-hidden="true">A</span>
          <span className="qa-row__label qa-row__label--a">답변</span>
          {a && <AnswerChip status={a.status} />}
          {card.status === "blocked" && <span className="w-chip w-chip--blocked">검증 차단</span>}
          {card.status === "failed" && <span className="w-chip w-chip--failed">시스템 오류</span>}
        </div>

        {card.status === "pending" && <Pending startedAt={card.startedAt} />}
        {card.status === "failed" && <p className="qa-answer__note">시스템 문제로 답을 만들지 못했어요. 잠시 뒤 다시 질문해 주세요. ({ERROR_TEXT[card.errorCode] ?? ERROR_TEXT.other_error})</p>}
        {(card.status === "blocked" || (card.status === "done" && !a)) && (
          <p className="qa-answer__note">근거로 확인되지 않은 수치는 내보내지 않아요.{card.reason ? ` 막힌 이유 · ${card.reason}` : ""}</p>
        )}
        {a && (
          <>
            <AnswerText text={a.answer_summary} figures={a.figures ?? []} />
            {caveats.map((c) => (
              <p key={c} className="qa-answer__note">{c === "ESTIMATED_SETTLEMENT" && <i className="w-tag">추정</i>} {CAVEAT_LABEL[c]?.text ?? CAVEAT_LABEL[c]?.label ?? c}</p>
            ))}
            {a.interpretation && <p className="qa-answer__note"><i className="w-tag">추정</i> {a.interpretation}</p>}
            {a.status === "refused" && onAlternative && (card.alternatives ?? []).map((alt) => (
              <p key={alt} className="w-info">대안 · {alt} <button type="button" className="h-link" onClick={() => onAlternative(alt)}>대안으로 질문하기</button></p>
            ))}
          </>
        )}

        {card.status !== "pending" && (
          <div className="qa-actions">
            <span className="h-muted">{a ? metaText(a.meta) || took : [took, card.status === "blocked" ? `재시도 ${card.retryCount ?? 2}회` : null].filter(Boolean).join(" · ")}</span>
            {mobile ? (
              <button type="button" className="h-btn h-btn--plain m-more" aria-haspopup="dialog" onClick={() => setMore(true)}><Ellipsis size={18} aria-hidden="true" /> 더 보기</button>
            ) : actions}
          </div>
        )}
        {more && <BottomSheet title="이 답으로" onClose={closeMore}><div className="m-actions">{actions}</div></BottomSheet>}
        {json && a && <pre className="w-json">{JSON.stringify(a, null, 2)}</pre>}
      </section>

      {panels}
      {a?.chart && <section className="qa-panel"><ChartView chart={a.chart} /></section>}
    </article>
  );
}
