import { ChevronRight, MessagesSquare } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";

import FollowUp from "../components/FollowUp.jsx";
import QuestionCard from "../components/QuestionCard.jsx";
import { carryFrom } from "../lib/answerParts.js";
import { DATA_MAX, EMPTY_CONDITION } from "../lib/facilities.js";
import { useScopeSync } from "../lib/hooks.js";
import { isVerified } from "../lib/labels.js";

// 질문과 근거: 질문·답변 → 근거와 한계 · 결과 상세 → 이어서 질문하기. 오래된 질문이 위, 최신이 아래이며 이전 질문은 한 줄로 접는다.
// 카드는 화면 메모리에 있고, 서버에 저장된 답의 질의 ID 를 주소(?q=, 오래된 것부터 최근 10개)에 남긴다.
// 새로고침하거나 검증로그에서 ?q= 로 들어오면 메모리에 없는 ID 를 GET /queries/{id} 로 다시 읽는다.
// 질문 답은 채점 경로 코드가 제공 데이터 전체를 읽는다 → 기준을 늘 보인다.
// 이어받을 조건은 직전에 검증을 통과한 답의 수치(설비·기간)에서 채우고, 사용자가 고치거나 "새 질문"으로 비운다.
const KEEP_IN_URL = 10;

export default function Answer({ cards, scope, onScope, onAsk, onScrap, onRestore }) {
  const basis = useOutletContext();
  const { facilities } = useScopeSync(basis, scope, onScope);
  const ordered = useMemo(() => [...cards].reverse(), [cards]);
  const latest = ordered[ordered.length - 1];
  const [params, setParams] = useSearchParams();
  const urlIds = params.get("q") ?? "";
  const [restoring, setRestoring] = useState(null); // null | "loading" | "failed"
  const requested = useRef(new Set()); // 한 번 읽으려 한 ID 는 다시 부르지 않는다

  // 주소에 있는데 메모리에 없는 답을 서버에서 다시 읽는다
  useEffect(() => {
    const missing = urlIds.split(",").filter((id) => id && !requested.current.has(id) && !cards.some((c) => c.queryId === id));
    if (!missing.length) return;
    missing.forEach((id) => requested.current.add(id));
    setRestoring("loading");
    onRestore(missing).then((n) => setRestoring(n < missing.length ? "failed" : null));
  }, [urlIds, cards, onRestore]);

  // 서버에 저장된 답만 주소에 남긴다(화면 오류·시간 초과처럼 저장 안 된 카드는 다시 읽을 수 없음)
  const storedIds = ordered.filter((c) => c.stored && c.queryId).map((c) => c.queryId).slice(-KEEP_IN_URL).join(",");
  useEffect(() => {
    if (storedIds && storedIds !== urlIds) setParams({ q: storedIds }, { replace: true });
  }, [storedIds, urlIds, setParams]);
  const [opened, setOpened] = useState([]); // 다시 펼친 이전 질문
  const [text, setText] = useState("");
  const input = useRef(null);
  const latestRef = useRef(null);
  const dataUntil = cards.find((c) => c.dataScope?.data_until)?.dataScope.data_until ?? DATA_MAX;

  const done = [...ordered].reverse().find((c) => c.status === "done" && isVerified(c.answer));
  const carry = useMemo(() => carryFrom(done?.answer?.figures ?? []), [done?.answer]);
  // 조건은 직전 답이 바뀔 때마다 그 답에서 새로 채운다(사용자가 고친 값은 같은 답에서만 유지)
  const [edited, setEdited] = useState({ key: null, cond: EMPTY_CONDITION });
  const cond = edited.key === (done?.id ?? null) ? edited.cond : { units: carry.units, period: carry.period };
  const setCond = (next) => setEdited({ key: done?.id ?? null, cond: next });

  // 새 질문 카드가 생기면 그 카드로 내려간다(결과가 먼저 보이게)
  useEffect(() => { latestRef.current?.scrollIntoView({ block: "start" }); }, [ordered.length]);

  async function submit() {
    const question = text.trim();
    const has = cond.units.length > 0 || cond.period !== null;
    setText("");
    const result = await onAsk(question, { scope: has ? { facilityIds: cond.units, start: cond.period?.start ?? null, end: cond.period?.end ?? null } : null });
    if (result?.state === "failed") setText((t) => t || question); // 실패하면 이전 답과 입력을 그대로 둔다
  }

  function reask(card) {
    setText(card.question);
    const s = card.scope;
    setCond({ units: s?.facilityIds ?? [], period: s?.start && s?.end ? { start: s.start, end: s.end } : null });
    input.current?.focus();
    input.current?.scrollIntoView({ block: "center" });
  }

  return (
    <div className="w-page w-page--narrow qa-page">
      <header className="qa-head">
        <p className="qa-crumb"><Link to="/">질문하기</Link><ChevronRight size={14} aria-hidden="true" /><span>질문과 근거</span></p>
        <h1><MessagesSquare size={28} aria-hidden="true" /> 질문과 근거</h1>
      </header>

      {restoring === "loading" && <p className="h-muted" role="status">이전 답을 불러오는 중이에요…</p>}
      {restoring === "failed" && <p className="h-muted" role="alert">이전 답 일부를 불러오지 못했어요. 검증로그에서 기록을 확인해 주세요.</p>}
      {ordered.length === 0 && restoring !== "loading" && (
        <section className="qa-card"><p className="w-empty">아직 질문이 없어요. 아래에서 질문하거나 <Link to="/" className="h-link">홈</Link>의 자주 하는 질문으로 시작해 보세요.</p></section>
      )}
      {ordered.map((card) => (
        <div key={card.id} ref={card === latest ? latestRef : undefined} className="qa-item">
          <QuestionCard card={card} collapsed={card !== latest && !opened.includes(card.id)}
            onExpand={() => setOpened((ids) => [...ids, card.id])} onScrap={onScrap} onReask={reask} onAlternative={(alt) => onAsk(alt, { scope: null })} />
        </div>
      ))}

      <FollowUp ref={input} first={ordered.length === 0} facilities={facilities} cond={cond} onCond={setCond}
        candidates={carry.periods} publicUntil={basis.publicUntil} dataUntil={dataUntil}
        text={text} onText={setText} onSubmit={submit} onNew={() => { setCond(EMPTY_CONDITION); setText(""); input.current?.focus(); }} />
    </div>
  );
}
