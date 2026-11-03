import { CalendarDays, Check, CircleAlert, CircleCheck, FileText, Info, Lock } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { createReport, fetchFacilities } from "../api/queries.js";
import { DATA_MAX, DATA_MIN, FACILITY_NAMES } from "../lib/facilities.js";
import { useElapsed, useLoad } from "../lib/hooks.js";
import { createErrorText } from "../lib/reportRun.js";
import { REPORT_KINDS, SECTION_LABEL, comparePeriods, latestStart, periodOf, periodProblem, rangeLabel, reportKind, snapStart } from "../lib/reportPeriods.js";

// 끌 수 있는 절(계약 optional_section). 일별실적은 주간만. 확인사항·계산근거는 늘 들어가서 잠근다(BE 전달 자료 2-2).
const OPTIONAL = { weekly: ["daily", "facility"], monthly: ["facility"] };
const LOCKED = ["확인사항", "계산근거"];

const PROBLEM_TEXT = {
  period_invalid: "주간은 월요일, 월간은 1일에 시작해요.",
  out_of_range: `데이터 기간(${DATA_MIN} ~ ${DATA_MAX}) 밖이에요.`,
};

function Making({ startedAt }) {
  const sec = useElapsed(startedAt);
  return <span className="r-status" role="status">보고서 만드는 중 · {sec}초</span>;
}

// 비교 기간 칸 글자: 주간 "2025.04.07 ~ 2025.04.13", 월간 "2025.03.01 ~ 2025.03.31 · 전년 동월 2024.04"
function compareText(kind, start) {
  const [prev, prevYear] = comparePeriods(kind, start);
  const out = (c) => (c.outside ? " (데이터 기간 밖 · 비교 불가)" : "");
  if (kind === "weekly") return `${rangeLabel(prev)}${out(prev)}`;
  return `${rangeLabel(prev)}${out(prev)} · 전년 동월 ${prevYear.start.slice(0, 7).replace("-", ".")}${out(prevYear)}`;
}

// 대상 설비 버튼은 발전소별 한 줄씩(보령 BR-* / 신보령 SB-*). 한 발전소 설비가 다음 줄로 혼자 넘어가지 않게.
const PLANTS = [["BR-", "보령"], ["SB-", "신보령"]];

// 운영보고서 ① 보고서 생성(채택 시안 1_보고서생성_목록_v2). 종류 · 대상 기간(완결된 주·월) · 비교 기간 · 대상 설비 · 포함 내용.
// 요청은 { report_kind, period_start, facility_ids?, sections } 그대로 보낸다. 숫자는 만들지 않는다.
// onBasisStale: 리플레이 세대가 바뀌어(409) 자료 기준을 다시 읽어야 할 때 부른다. 다시 만들기는 사용자가 누른다.
export default function ReportCreate({ publicUntil, ready, onCreated, onBasisStale }) {
  const [kind, setKind] = useState("weekly");
  const [starts, setStarts] = useState({ weekly: null, monthly: null });
  const [picked, setPicked] = useState(null); // null = 전체(facility_ids 를 보내지 않음)
  const [on, setOn] = useState({ daily: true, facility: true });
  const [run, setRun] = useState({ status: "idle" });
  const dateRef = useRef(null);
  const facilities = useLoad(() => fetchFacilities(publicUntil), ready ? publicUntil : null);

  // 처음 값 = 자료 기준까지 끝난 마지막 주·달. 자료 기준이 바뀌면(리플레이 진행) 고른 기간이 아직 되는지 다시 본다.
  useEffect(() => {
    if (!ready) return;
    setStarts((s) => Object.fromEntries(REPORT_KINDS.map(({ kind: k }) => [k, s[k] && !periodProblem(k, s[k], publicUntil) ? s[k] : latestStart(k, publicUntil)])));
  }, [ready, publicUntil]);

  const k = reportKind(kind);
  const start = starts[kind];
  const period = start ? periodOf(kind, start) : null;
  const end = period?.end;
  const problem = start ? periodProblem(kind, start, publicUntil) : null;

  // 대상 설비 후보: 보고서 종료일까지 첫 기록이 있는 설비(be 의 생략 규칙과 같은 기준). 목록은 /api/facilities.
  const available = useMemo(() => (facilities.data ?? []).filter((f) => !f.dataStart || !end || f.dataStart <= end).map((f) => f.id), [facilities.data, end]);
  const chosen = useMemo(() => {
    const kept = (picked ?? []).filter((id) => available.includes(id));
    return kept.length === 0 || kept.length === available.length ? null : kept;
  }, [picked, available]);

  const sections = OPTIONAL[kind].filter((s) => on[s]);
  const making = run.status === "making";
  const canMake = ready && start && !problem && !making;

  function pickDate(value) {
    if (!value) return;
    setStarts((s) => ({ ...s, [kind]: snapStart(kind, value) }));
    setRun({ status: "idle" });
  }
  function openPicker() {
    try { dateRef.current?.showPicker(); } catch { dateRef.current?.focus(); }
  }
  function toggle(id) {
    const base = chosen ?? [];
    setPicked(base.includes(id) ? base.filter((x) => x !== id) : [...base, id]);
  }

  async function make() {
    setRun({ status: "making", startedAt: Date.now() });
    try {
      const res = await createReport({ kind, periodStart: start, facilityIds: chosen, sections });
      setRun({ status: "done", id: res.document_id, text: `${rangeLabel(period)} ${k.name}` });
      onCreated(res.document_id);
    } catch (e) {
      // 어느 기간의 오류인지 같이 둔다. 자료 기준이 바뀌어 기간이 다시 맞춰지면 이전 기간의 오류는 보이지 않는다
      setRun({ status: "error", text: createErrorText(e, { kind, publicUntil }), kind, start });
      if (e?.code === "replay_generation_changed") onBasisStale?.();
    }
  }

  return (
    <section className="w-card r-create" aria-labelledby="r-create-title">
      <h2 id="r-create-title" className="r-cardtitle">보고서 생성</h2>
      <div className="r-seg" role="group" aria-label="보고서 종류">
        {REPORT_KINDS.map((x) => (
          <button key={x.kind} type="button" className={kind === x.kind ? "is-on" : ""} aria-pressed={kind === x.kind}
            onClick={() => { setKind(x.kind); setRun({ status: "idle" }); }}>{x.tab}</button>
        ))}
      </div>

      <div className="r-grid2">
        <div className="r-field">
          <span className="r-label" id="r-period-label">1. 대상 기간</span>
          <div className="r-period">
            <button type="button" className="r-input" aria-describedby="r-period-label" aria-label={`대상 기간 ${period ? rangeLabel(period) : ""}, 이 날짜가 든 ${k.unit} 고르기`} disabled={!start} onClick={openPicker}>
              <CalendarDays size={16} aria-hidden="true" />
              <span>{period ? rangeLabel(period) : "자료 기준 확인 중"}</span>
              <CalendarDays size={16} aria-hidden="true" className="r-input__end" />
            </button>
            <input ref={dateRef} type="date" className="r-date" tabIndex={-1} aria-hidden="true" min={DATA_MIN} max={publicUntil}
              value={start ?? ""} onChange={(e) => pickDate(e.target.value)} />
          </div>
          {problem && <span className="h-error-text" role="alert">{PROBLEM_TEXT[problem] ?? `자료 기준(~${publicUntil})까지 끝나지 않은 ${k.unit}이에요.`}</span>}
        </div>

        <div className="r-field">
          <span className="r-label">비교 기간 ({kind === "weekly" ? "전주" : "전월 · 전년 동월"})</span>
          <div className="r-input r-input--read" aria-readonly="true">
            <CalendarDays size={16} aria-hidden="true" />
            <span>{start ? compareText(kind, start) : "—"}</span>
            <CalendarDays size={16} aria-hidden="true" className="r-input__end" />
          </div>
        </div>
      </div>

      <div className="r-field">
        <span className="r-label">2. 대상 설비</span>
        <div className="r-units" role="group" aria-label="대상 설비">
          <button type="button" className={`r-chip${chosen ? "" : " is-on"}`} aria-pressed={!chosen} onClick={() => setPicked(null)}
            title="보고서 종료일까지 첫 기록이 확인된 설비 전체(가동 설비 수가 아님)">
            {available.length ? `${available.length}기 ` : ""}전체
          </button>
          <div className="r-units__plants">
            {PLANTS.map(([prefix, name]) => {
              const ids = available.filter((id) => id.startsWith(prefix));
              return ids.length > 0 && (
                <div key={prefix} className="r-chips" role="group" aria-label={name}>
                  {ids.map((id) => (
                    <button key={id} type="button" className={`r-chip${chosen?.includes(id) ? " is-on" : ""}`} aria-pressed={Boolean(chosen?.includes(id))}
                      title={FACILITY_NAMES[id]} onClick={() => toggle(id)}>{id}</button>
                  ))}
                </div>
              );
            })}
          </div>
        </div>
        {facilities.status === "error" && <span className="h-muted">설비 목록을 불러오지 못해 전체로만 만들 수 있어요.</span>}
      </div>

      <div className="r-field">
        <span className="r-label">3. 보고서 포함 내용</span>
        <div className="r-checks">
          {OPTIONAL[kind].map((s) => (
            <label key={s} className="r-check">
              <input type="checkbox" checked={on[s]} onChange={(e) => setOn({ ...on, [s]: e.target.checked })} />
              <span className="r-check__box" aria-hidden="true"><Check size={14} /></span>{SECTION_LABEL[s]}
            </label>
          ))}
          <div className="r-locks">
            <div className="r-locks__row">
              {LOCKED.map((label) => (
                <span key={label} className="r-lock"><Lock size={16} aria-hidden="true" />{label} · 필수</span>
              ))}
            </div>
            <span className="r-locknote">데이터 한계·추정 표기는 항상 포함되며 해제할 수 없습니다.</span>
          </div>
        </div>
      </div>

      <div className="r-note">
        <span className="r-note__icon"><Info size={20} aria-hidden="true" /></span>
        <div>
          <strong>PDF 첫머리 요약 3문장 · 자동 포함</strong>
          <p>① 발전 실적 &nbsp; ② 비교 기간 대비 변화 &nbsp; ③ 확인사항·자료 한계</p>
        </div>
      </div>

      <div className="r-make">
        <div className="r-make__msg">
          {making && <Making startedAt={run.startedAt} />}
          {run.status === "error" && run.kind === kind && run.start === start && <span className="r-status r-status--warn" role="alert"><CircleAlert size={16} aria-hidden="true" />{run.text}</span>}
          {run.status === "done" && (
            <span className="r-status r-status--ok" role="status">
              <CircleCheck size={16} aria-hidden="true" />{run.text}를 만들어 저장했어요.
              <Link className="h-link" to={`/reports/${encodeURIComponent(run.id)}`}>열기</Link>
            </span>
          )}
        </div>
        <button type="button" className="h-btn h-btn--primary r-make__btn" disabled={!canMake} onClick={make}>
          <FileText size={18} aria-hidden="true" /> {making ? "만드는 중" : `${k.name.replace("운영보고서", "보고서")} 만들기`}
        </button>
      </div>
    </section>
  );
}
